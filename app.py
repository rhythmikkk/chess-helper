import os
os.environ['OPENBLAS_NUM_THREADS'] = '1'
os.environ['OMP_NUM_THREADS'] = '1'
import dashboard
import live,preferences,clockread,overlay
import ctypes
import queue
import sys
import threading
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from time import perf_counter
import chess
from engines import Engines
from review import stockfish_premove
from dataclasses import replace
from overlay import EvalBar
from vision import HERE, SAMPLE, LICHESS, Vision, highlights, last_move, locate, position, site_for, calibration
from overlay import user, Arrows, Select, Capture, desktop, dock_position, listen, pin
from windows import Instance, pin_handle, panel_frame
from tracking import Monitor

BG=dashboard.BG


class Panel(tk.Tk):
    def __init__(self,instance=None,testing=False):
        super().__init__()
        self.withdraw()
        self.overrideredirect(True)
        self.title('Chess Helper')
        self.configure(bg=BG)
        self.attributes('-topmost',True)
        self.resizable(False,False)
        if (HERE/'knight.ico').exists():
            self.iconbitmap(str(HERE/'knight.ico'))
        sw,sh=self.winfo_screenwidth(),self.winfo_screenheight()
        self.dpi = min(user.GetDpiForWindow(self.winfo_id())/96 or 1,(sh-96)/dashboard.HEIGHT,
                       max(.83,sw/2560))
        self.width,self.height = self.px(dashboard.WIDTH),self.px(dashboard.HEIGHT)
        # Centre the first window below the puzzle progress bar. On discovery
        # the board coordinates supersede this initial screen-relative position.
        left=min(sw-self.width-18,round(sw*.775)-self.width//2-8)
        top=min(sh-self.height-96,max(5,round(sh*.544)-self.height//2-20))
        self.geometry(f'{self.width}x{self.height}+{left}+{top}')
        self.docked=None
        self.c = tk.Canvas(self, bg=BG, highlightthickness=0,width=self.width,height=self.height)
        self.c.pack()
        self.c.bind('<Button-1>', self.click)
        self.dashboard=dashboard.Dashboard(self)
        self.update_idletasks()
        self.handle=panel_frame(self)
        self.drag_origin=None
        self.c.bind('<B1-Motion>',self.drag_panel)
        self.c.bind('<ButtonRelease-1>',self.end_drag,add='+')
        self.bind('<Alt-F4>',lambda e:self.quit_all())
        self.instance=instance
        self.foreground=None
        self.vision,self.arrows = Vision(), Arrows(self)
        self.bar=EvalBar(self)
        self.capture,self.monitor=Capture(),Monitor()
        self.pool = ThreadPoolExecutor(1)
        self.engines = Engines()
        self.events = queue.Queue()
        self.index = 0
        self.area = self.board = None
        self.fast,self.budget=True,80
        self.pending=False
        self.threshold,self.premove_alpha=35,70
        self.sf_premove=1
        self.pool.submit(self.engines.warm_up)
        self.black = False
        self.orientation = self.turn = None
        self.engine,self.elo,self.depth,self.count = 'Stockfish',1500,16,1
        self.active,self.auto,self.selecting = False,True,False
        self.read_job=None
        self.source = ''
        self.site = None
        self.palette=None
        self.last = None
        self.saved_area = None
        self.message = 'Откройте доску Chess.com или Lichess.'
        self.result = []
        self.testing=testing
        self.config_live=live.DEFAULTS.copy()
        self.cache={}
        self.saved_position=None
        self.elapsed=self.started=self.seconds=None
        self.clock_busy=False
        self.clock_box=None
        self.games=0
        self.timers=ThreadPoolExecutor(1)
        if not testing:
            preferences.restore(self)
        self.layout_live()
        if self.saved_position:
            x,y=self.saved_position
            if 0<=x<=sw-self.width and 0<=y<=sh-self.height:
                self.geometry(f'+{x}+{y}')
                self.docked=True
        self.after(500,self.read_clock)
        self.unavailable = set()
        self.render()
        if not testing:
            threading.Thread(target=listen,args=(self.events.put,),daemon=True).start()
        self.protocol('WM_DELETE_WINDOW',self.quit_all)
        self.after(10,self.poll)
        self.after(40,self.watch)
        self.bind('<Map>',self.restore_pin,add='+')
        self.bind('<FocusOut>',self.restore_pin,add='+')
        self.after(40,self.keep_visible)
        if not testing:
            self.deiconify()

    def layout_live(self):
        cfg=self.config_live
        overlay.STYLE.update({k:cfg[k] for k in overlay.STYLE})
        self.arrows.last=None
        self.height=self.px(dashboard.MINI if cfg['compact'] else dashboard.HEIGHT)
        self.geometry(f'{self.width}x{self.height}')
        self.c.configure(height=self.height)

    def apply_live(self):
        cfg=self.config_live
        if cfg['profile']=='Human':
            self.engine='Maia3'
        elif cfg['profile']!='Classic':
            self.engine='Stockfish'
        if cfg['profile']=='Ultra Bullet' or cfg['turbo']:
            self.fast=True
        self.layout_live()
        if self.area and self.overlaps():
            self.dock()
        self.cache.clear()
        self.analyse()

    def compact(self):
        self.config_live['compact']=not self.config_live['compact']
        self.layout_live()
        if self.area and self.overlaps():
            self.dock()
        self.render()

    def pick_clock(self):
        self.selecting=True
        self.withdraw()
        def finish(box):
            if box:
                self.clock_box=box
                self.config_live['clock']=True
            self.deiconify()
            self.selecting=False
        self.after(80,lambda:Select(self,finish,True))

    def read_clock(self):
        if not self.testing and self.config_live['clock'] and self.active and self.area and not self.clock_busy and not self.selecting:
            self.clock_busy=True
            area=self.area
            box=self.clock_box
            def scan():
                try:
                    value=clockread.detect(area,box)
                except Exception:
                    value=None
                self.events.put(('clock',area,value))
            self.timers.submit(scan)
        self.after(850,self.read_clock)

    def restore_pin(self,event):
        if event.widget is self:
            self.handle=panel_frame(self)
            self.after(45,self.pin_windows)

    def pin_windows(self,force=False):
        if not self.selecting and self.grab_current() is None:
            if self.arrows.visible:
                pin_handle(self.arrows.hwnd,force)
            if self.bar.visible:
                pin_handle(self.bar.hwnd,force)
            pin(self,force)

    def keep_visible(self):
        fg=user.GetForegroundWindow()
        if self.instance and not self.selecting and self.instance.requested():
            if user.IsIconic(self.handle):
                user.ShowWindow(self.handle,9)
            self.deiconify()
            self.lift()
            self.pin_windows(True)
        elif fg!=self.foreground:
            self.foreground=fg
            self.pin_windows(True)
        self.after(250,self.keep_visible)

    def px(self,x):
        return round(x*self.dpi)

    def hit(self,e):
        for x,y,a,b,cb in self.hits:
            if x <= e.x/self.dpi <= a and y <= e.y/self.dpi <= b:
                return cb

    def click(self,e):
        if not self.selecting:
            self.dashboard.dismiss()
            self.dashboard.press(e)
            cb = self.hit(e)
            if cb:
                cb()
            elif e.y<self.px(80):
                self.drag_origin=(e.x,e.y)

    def drag_panel(self,e):
        if self.drag_origin:
            dx,dy=self.drag_origin
            left,top,w,h=desktop()
            x=max(left,min(left+w-self.width,e.x_root-dx))
            y=max(top,min(top+h-self.height,e.y_root-dy))
            self.geometry(f'+{x}+{y}')

    def end_drag(self,e):
        self.drag_origin=None

    def minimize(self):
        self.dashboard.release(None)
        user.ShowWindow(self.handle,6)

    def render(self):
        self.dashboard.render()

    def parameter(self):
        if self.engine=='Maia3' or self.config_live['profile']=='Hybrid':
            return 'Рейтинг Elo',self.elo,0,5000,100
        if self.fast:
            return 'Время поиска, мс',self.budget,20,500,20
        return 'Глубина поиска',self.depth,6,24,1

    def edit_premove(self,alpha):
        if not alpha and self.engine=='Stockfish' and self.config_live['profile']!='Hybrid':
            self.sf_premove=(self.sf_premove+1)%3
            self.analyse()
            return
        title='Непрозрачность стрелки, %' if alpha else 'Вероятность хода соперника, %'
        value=self.premove_alpha if alpha else self.threshold
        def apply(n):
            if alpha:
                self.premove_alpha=n
            else:
                self.threshold=n
            self.analyse()
        self.dashboard.edit(title+'  ·  0 выкл.',value,apply,(0,100))

    def edit_value(self):
        title,value,low,high,_=self.parameter()
        self.dashboard.edit(title,value,lambda n:self.adjust(0,n),(low,high))

    def adjust(self,d,n=None):
        _,value,low,high,step=self.parameter()
        if n is None:
            n=max(low,min(high,value+d*step))
        if n==value:
            return
        if self.engine=='Maia3' or self.config_live['profile']=='Hybrid':
            self.elo=n
        elif self.fast:
            self.budget=n
        else:
            self.depth=n
        self.analyse()

    def mode(self,fast):
        if not fast and (self.config_live['profile']=='Ultra Bullet' or self.config_live['turbo']):
            self.config_live.update(profile='Classic',turbo=False)
            self.fast=False
            self.analyse()
        elif self.fast!=fast:
            self.fast=fast
            self.analyse()

    def lines(self,n):
        if self.count!=n:
            self.count=n
            self.analyse()

    def toggle_engine(self):
        self.switch('Maia3' if self.engine=='Stockfish' else 'Stockfish')

    def switch(self,name):
        if self.engine!=name or self.config_live['profile']!='Classic':
            self.config_live['profile']='Classic'
            self.engine=name
            self.analyse()

    def clear(self,keep_bar=False):
        self.index+=1
        self.engines.stop()
        self.pending=False
        self.arrows.withdraw()
        if not keep_bar:
            self.bar.withdraw()
        self.result=[]

    def analyse(self,detected=None):
        self.started=detected or perf_counter()
        self.elapsed=None
        self.clear(keep_bar=bool(self.active and self.area and self.board))
        if not self.active or self.board is None:
            self.render()
            return
        if self.board.is_game_over():
            if self.area:
                winner=self.board.outcome().winner
                self.bar.show(self.area,.5 if winner is None else float(winner),self.black)
            self.message=('Жду следующую позицию' if self.auto and self.area else 'Партия завершена')
            self.render()
            return
        self.pending=True
        self.message='Расчёт…'
        i=self.index
        args=(self.board.copy(),self.engine,self.elo,self.depth,self.count,
              self.budget if self.fast else None,self.black,
              self.threshold if self.engine=='Maia3' or self.config_live['profile']=='Hybrid' else self.sf_premove,self.premove_alpha)

        config=self.config_live.copy()
        def outdated():
            return self.index!=i

        def run():
            if outdated():
                return
            start=perf_counter()
            def deliver(kind,lines):
                if not outdated():
                    self.events.put((kind,i,lines,round((perf_counter()-start)*1000)))
            try:
                live.play(self.engines,args,config,self.cache,deliver,outdated)
            except Exception as e:
                deliver('error',str(e))
        self.pool.submit(run)
        self.render()

    def show_arrows(self):
        if self.area and self.result:
            try:
                # Flipping a board may reuse the search but changes whose
                # reply is needed, including for results still in flight.
                if self.engine=='Stockfish' and self.config_live['profile']=='Classic' and self.result[0].live is None:
                    main=self.result[0]
                    reply=stockfish_premove(self.board,main,self.black,self.sf_premove,self.premove_alpha)
                    self.result[0]=replace(main,reply=reply)
                ev=self.result[0].evaluation
                if ev:
                    self.bar.show(self.area,ev.white,self.black)
                elif self.bar.visible:
                    self.bar.show(self.area,self.bar.last[1],self.black)
                self.arrows.show(self.area,self.result,self.black)
                if self.elapsed is None and self.started:
                    self.elapsed=round(1000*(perf_counter()-self.started))
                self.monitor.arrows(self.result+overlay.sequence(self.result[0]),self.black)
            except OSError:
                self.arrows.withdraw()
                self.message='Не удалось отобразить стрелки.'

    def poll(self):
        last=None
        while not self.events.empty():
            kind,i,*args=self.events.get_nowait()
            if kind=='clock':
                self.clock_busy=False
                if self.area==i and self.active and self.seconds!=args[0]:
                    self.seconds=args[0]
                    self.render()
            elif kind=='key':
                if i==9 and self.active and self.selecting and self.area:
                    self.cancel_scan()
                elif not self.selecting:
                    {7:self.toggle_engine,8:self.scan,9:self.pause}[i]()
            elif kind=='unavailable':
                self.unavailable.add(i)
                self.render()
            elif i==self.index and self.active:
                last=kind,i,args
        if last and last[1]==self.index and self.active:
            kind,i,(data,ms)=last
            if self.selecting:
                self.events.put((kind,i,data,ms))
            elif kind=='error':
                self.pending=False
                self.bar.withdraw()
                self.message='Ошибка движка · '+data[:62]
                self.render()
            else:
                self.pending=kind=='preview'
                self.result=data
                if not self.pending and (not data or data[0].evaluation is None):
                    self.bar.withdraw()
                if self.pending:
                    self.message=f'Первый вариант за {ms} мс · уточняю'
                elif self.engine=='Maia3':
                    self.message=f'Maia3 · {self.elo} Elo · {ms} мс'
                else:
                    self.message=f'SF за белых · {ms} мс'
                if not data:
                    self.arrows.withdraw()
                    self.message='Нет тактического продолжения' if self.config_live['profile']=='Tactical' else 'Нет вариантов'
                self.show_arrows()
                self.render()
        self.after(6 if self.pending or (self.active and self.fast) else 25,self.poll)

    def watch(self):
        delay=100
        if (self.active and self.area and self.auto and not self.selecting
                and self.monitor.ref is not None and self.grab_current() is None):
            try:
                delay=9 if self.config_live['turbo'] or self.config_live['profile']=='Ultra Bullet' else (19 if self.fast else 115)
                if self.board and self.board.is_game_over():
                    delay=40 if self.fast else 190
                frame=self.capture(self.area)
                if self.monitor.moved(frame,self.fast):
                    self.scan(automatic=True,frame=frame)
                elif self.monitor.previous is not None or self.monitor.single_count in (1,2):
                    delay=14 if self.fast else 40
            except OSError:
                self.pause()
        self.after(delay,self.watch)

    def toggle_auto(self):
        self.auto=not self.auto
        if self.auto and self.area and self.active:
            self.scan(automatic=True)
        else:
            if self.board and self.board.is_game_over():
                self.message='Партия завершена'
            self.render()

    def select(self):
        self.clear()
        self.selecting=True
        self.withdraw()
        def finish(area):
            self.selecting=False
            if area:
                self.area=area
                self.board=None
                self.saved_area=None
                self.scan()
            else:
                self.deiconify()
                self.analyse()
        self.after(100,lambda:Select(self,finish))

    def find(self):
        self.area=self.saved_area=None
        self.docked=None
        self.scan()

    def scan(self,automatic=False,frame=None):
        self.detected=perf_counter()
        if self.selecting:
            return
        self.selecting=True
        had_ink=self.arrows.visible
        if automatic:
            # Keep the current engine result until the position actually changes.
            self.arrows.withdraw()
        else:
            self.clear(keep_bar=bool(self.area))
        self.active=True
        if not self.area:
            self.area=self.saved_area
            self.saved_area=None
        hide=not self.area or self.overlaps()
        if hide:
            self.withdraw()
        delay=42 if hide else (12 if had_ink else 0)
        self.read_job=self.after(delay,self.read_screen,automatic,0,None if delay else frame)

    def cancel_scan(self):
        if self.read_job is not None:
            self.after_cancel(self.read_job)
            self.read_job=None
            self.selecting=False
            if self.state()=='withdrawn':
                self.deiconify()
            self.pause()

    def overlaps(self):
        x,y,s=self.area
        left,top=self.winfo_rootx(),self.winfo_rooty()
        return left<x+s and left+self.width>x and top<y+s and top+self.height>y

    def dock(self):
        px,py=dock_position(self.area,desktop(),self.width,self.height,self.site==LICHESS)
        self.geometry(f'{self.width}x{self.height}+{px}+{py}')
        self.update_idletasks()
        self.docked=self.area

    def read_screen(self,automatic=False,attempt=0,frame=None):
        self.read_job=None
        img=None
        try:
            if not self.area:
                area,img,raw,black=locate(self.capture(),self.vision,self.orientation,desktop()[:2])
            else:
                area=self.area
                img=frame if frame is not None else self.capture(area)
                try:
                    raw,black=self.vision.read(img,self.orientation)
                except ValueError as original:
                    # Do not keep searching the desktop during a move animation.
                    if attempt<2:
                        raise
                    # The old panel can cover the new board after changing tabs.
                    if (attempt==2 and self.state()!='withdrawn'
                            and (not automatic or (self.site and site_for(img)!=self.site))):
                        self.withdraw()
                        self.read_job=self.after(42,self.read_screen,automatic,3)
                        return
                    try:
                        area,img,raw,black=locate(self.capture(),self.vision,self.orientation,
                                                  desktop()[:2],previous=area,previous_site=self.site)
                    except ValueError:
                        raise original
            site=site_for(img)
            prev=self.board if self.source=='С экрана' and self.site==site else None
            last=last_move(raw,black,highlights(img))
            board=position(raw,black,self.turn,prev,last)
            if (automatic and prev is not None and board is not prev and not board.move_stack
                    and attempt<2 and self.turn is None and board.board_fen()!=prev.board_fen()):
                # Don't commit a plausible but incomplete frame during animation.
                self.read_job=self.after(22,self.read_screen,automatic,attempt+1)
                return
            if board.move_stack:
                # When the screen is between moves its highlights can still
                # describe the preceding position.
                last=board.peek()
            elif last and board.color_at(last.to_square)==board.turn:
                last=None
        except (ValueError,OSError) as exc:
            if self.area and attempt<3:
                self.read_job=self.after((30,55,115)[attempt],self.read_screen,automatic,attempt+1)
                return
            self.selecting=False
            if self.state()=='withdrawn':
                self.deiconify()
            self.clear()
            self.monitor.reset(img)
            self.message=str(exc)
            self.board=None
            self.source=''
            if not self.area or img is None:
                self.active=False
            self.render()
            return

        self.monitor.reset(img)
        old_black,old_last,old_site=self.black,self.last,self.site
        old_palette=self.palette
        self.palette=tuple('#%02x%02x%02x'%tuple(rgb) for rgb in calibration(img)[1])
        self.site=site
        self.last=last
        self.board=board
        self.area,self.black,self.source=area,black,'С экрана'
        if self.state()=='withdrawn':
            self.deiconify()
        if self.docked is None or (old_site and old_site!=site) or self.overlaps():
            self.dock()
        self.selecting=False
        self.pin_windows()
        if automatic and board is prev and not ((self.engine=='Maia3' or self.config_live['profile']!='Classic' or self.config_live['chain']>1) and old_black!=black):
            # A changed highlight or a relocated board needs no new search.
            if old_black!=black and self.result:
                main=self.result[0]
                reply=stockfish_premove(board,main,black,self.sf_premove,self.premove_alpha)
                trial=live.pushed(board,main.move) if board.turn!=black else board
                risk,coverage=live.reply_risk(trial,reply) if reply and self.config_live['guard'] else ('','')
                self.result[0]=replace(main,reply=reply,live=live.Details(risk=risk,coverage=coverage,sequence=(reply,) if reply else ()))
            self.show_arrows()
            if old_black!=black or old_last!=last or old_palette!=self.palette:
                self.render()
            return
        if board.board_fen()==chess.STARTING_BOARD_FEN and (not prev or prev.board_fen()!=board.board_fen()):
            self.games+=1
            self.cache.clear()
            self.seconds=None
        self.analyse(self.detected)

    def pause(self):
        if not self.active:
            if self.area or not self.board:
                self.scan()
            else:
                self.active=True
                self.analyse()
        else:
            self.active=False
            self.clear()
            self.message='Подсказки и захват экрана приостановлены.'
            self.render()

    def flip(self):
        self.orientation={None:False,False:True,True:None}[self.orientation]
        if self.area:
            self.board=None
            self.scan()
        else:
            self.black=self.orientation if self.orientation is not None else bool(self.board and not self.board.turn)
            self.analyse()

    def change_turn(self):
        self.turn={None:True,True:False,False:None}[self.turn]
        if self.area:
            self.board=None
            self.scan()
        elif self.board:
            b=chess.Board(self.input_fen)
            if self.turn is not None and b.turn!=self.turn:
                b.turn=self.turn
                b.ep_square=None
            if b.is_valid():
                self.board=b
                self.analyse()
            else:
                self.turn=None
                self.message='Эта сторона не может ходить в данной позиции.'
                self.render()
        else:
            self.render()

    def enter_fen(self):
        try:
            initial=self.clipboard_get().strip()
            if len(initial)>120 or initial.count('/')!=7:
                initial=''
        except tk.TclError:
            initial=''
        self.dashboard.edit('Анализ позиции  ·  FEN',initial,lambda fen:self.manual(fen,'Из FEN'))

    def demo(self):
        self.manual(SAMPLE,'Пример задачи')

    def manual(self,fen,source):
        try:
            b=chess.Board(fen)
            if not b.is_valid():
                raise ValueError()
        except ValueError:
            self.message='Проверьте FEN и очередь хода.'
            self.render()
            return
        if self.area:
            self.saved_area=self.area
        self.area=None
        self.board=b
        self.input_fen=b.fen()
        self.turn=None
        self.black=self.orientation if self.orientation is not None else not b.turn
        self.source=source
        self.active=True
        self.analyse()

    def copy_fen(self):
        self.clipboard_clear()
        self.clipboard_append(self.board.fen())
        self.message='FEN скопирован.'
        self.render()

    def quit_all(self):
        preferences.save(self)
        self.timers.shutdown(wait=False,cancel_futures=True)
        self.clear()
        self.capture.close()
        self.arrows.close()
        self.bar.close()
        self.pool.submit(self.engines.close)
        self.pool.shutdown(wait=False)
        self.destroy()


if __name__=='__main__':
    user.SetProcessDpiAwarenessContext(-4)
    instance=Instance()
    if instance.event:
        try:
            app=Panel(instance)
            if '--demo' in sys.argv:
                app.demo()
            app.mainloop()
        finally:
            instance.close()
