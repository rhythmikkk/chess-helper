"""Retained Tk panel. Only modified sections are redrawn on engine updates."""
from time import perf_counter
import tkinter as tk
import chess
import preferences
from review import LABEL,score_label
from overlay import arrow_color
from vision import square

WIDTH,HEIGHT,MINI=408,738,166
BG='#12151b'
CARD='#1b2029'
EDGE='#303743'
SUB='#272e39'
WELL='#12161d'
FG='#f3f6fa'
MUTE='#a4afbf'
LIME='#a4ed60'
SELECT='#30432c'


def mix(a,b,t):
    return '#'+bytes(round(x+(y-x)*t) for x,y in zip(bytes.fromhex(a[1:]),bytes.fromhex(b[1:]))).hex()


class Dashboard:
    def __init__(self,p):
        self.p,self.c,self.px=p,p.c,p.px
        self.editor=None
        self.groups={}
        self.buttons={}
        self.tweens={}
        self.old_fills={}
        self.timer=None
        self.hot=self.down=None
        self.compact=None
        self.slide=None
        self.auto=None
        self.status=None
        self.c.bind('<Motion>',self.motion)
        self.c.bind('<Leave>',lambda e:self.motion(None))
        self.c.bind('<ButtonRelease-1>',self.release)

    def motion(self,e):
        key=next((k for k in self.buttons if e and k[0]<=e.x/self.p.dpi<k[2]
                  and k[1]<=e.y/self.p.dpi<k[3]),None)
        if key!=self.hot:
            old,self.hot=self.hot,key
            self.c.configure(cursor='hand2' if key else '')
            self.tint(old)
            self.tint(key)

    def press(self,e):
        self.motion(e)
        self.down=self.hot
        self.tint(self.down)

    def release(self,e):
        old,self.down=self.down,None
        self.tint(old)

    def tint(self,key):
        if key in self.buttons:
            item,base,_=self.buttons[key]
            color=mix(base,'#000000',.16) if key==self.down else mix(base,'#ffffff',.095) if key==self.hot else base
            self.fade(item,color)

    def fade(self,item,color):
        old=self.c.itemcget(item,'fill')
        if old==color:
            self.tweens.pop(item,None)
            return
        self.tweens[item]=(old,color,perf_counter())
        if self.timer is None:
            self.timer=self.c.after(15,self.tick)

    def tick(self):
        now=perf_counter()
        for item,(a,b,start) in list(self.tweens.items()):
            t=min(1,(now-start)/.15)
            self.c.itemconfigure(item,fill=mix(a,b,1-(1-t)**3))
            if t==1:
                del self.tweens[item]
        if self.slide:
            item,x,y,target,start=self.slide
            t=min(1,(now-start)/.15)
            cx=target+(x-target)*(1-t)**3
            self.c.coords(item,*map(self.px,(cx-5.5,y-5.5,cx+5.5,y+5.5)))
            if t==1:
                self.slide=None
        self.timer=self.c.after(16,self.tick) if self.tweens or self.slide else None

    def change(self,tag,*state):
        self.tag=tag
        if self.groups.get(tag)==state:
            return False
        self.groups[tag]=state
        self.c.delete(tag)
        for key,(item,_,group) in list(self.buttons.items()):
            if group==tag:
                self.tweens.pop(item,None)
                self.old_fills[key]=self.buttons.pop(key)[1]
        return True

    def text(self,x,y,label,size=13,color=FG,bold=False,anchor='w',mono=False,**kw):
        font='Consolas' if mono else 'Segoe UI'
        return self.c.create_text(self.px(x),self.px(y),text=label,anchor=anchor,fill=color,
              font=(font,-self.px(size),'bold' if bold else 'normal'),tags=self.tag,**kw)

    def box(self,x,y,w,h,fill=CARD,r=12,edge=''):
        r=min(w/2,h/2,r)
        pts=(x+r,y,x+r,y,x+w-r,y,x+w-r,y,x+w,y,x+w,y+r,x+w,y+r,
             x+w,y+h-r,x+w,y+h-r,x+w,y+h,x+w-r,y+h,x+w-r,y+h,
             x+r,y+h,x+r,y+h,x,y+h,x,y+h-r,x,y+h-r,x,y+r,x,y+r,x,y)
        return self.c.create_polygon(*map(self.px,pts),fill=fill,outline=edge,smooth=True,
                                     splinesteps=12,tags=self.tag)

    def line(self,*coords,color=EDGE,width=1):
        self.c.create_line(*map(self.px,coords),fill=color,width=max(1,self.px(width)),
                           capstyle='round',tags=self.tag)

    def dot(self,x,y,r,color):
        return self.c.create_oval(*map(self.px,(x-r,y-r,x+r,y+r)),fill=color,outline='',tags=self.tag)

    def button(self,x,y,w,h,label,cb,fill=SUB,color=FG,size=13,mono=False,r=8):
        key=(x,y,x+w,y+h)
        start=self.old_fills.pop(key,fill)
        item=self.box(x,y,w,h,start,r)
        self.buttons[key]=(item,fill,self.tag)
        if start!=fill or key==self.hot:
            self.tint(key)
        self.text(x+w/2,y+h/2,label,size,color,True,'center',mono)
        self.hits.append((*key,cb))

    def segment(self,x,y,w,names,current,action,h=38):
        self.box(x,y,w,h,WELL,10,EDGE)
        step=(w-8)/len(names)
        for i,name in enumerate(names):
            on=i==current
            self.button(x+4+i*step,y+4,step-1,h-8,name,lambda j=i:action(j),
                        SELECT if on else WELL,LIME if on else MUTE,13,False,7)

    def render(self):
        p=self.p
        cfg=p.config_live
        if self.editor is not None and self.context!=self.edit_context():
            self.dismiss()
        compact=cfg['compact']
        if compact!=self.compact:
            self.c.delete('all')
            self.groups.clear()
            self.buttons.clear()
            self.old_fills.clear()
            self.tweens.clear()
            self.slide=self.auto=None
            self.compact=compact
            self.status=None
        self.hits=[]
        profile=cfg['profile']
        status='Пауза' if not p.active else 'Расчёт' if p.pending else 'Готово' if p.result else 'Ожидание'
        if self.change('base'):
            if not compact:
                for y,h in ((82,152),(246,182),(440,176)):
                    self.box(14,y,380,h,CARD,14,EDGE)
                self.line(30,184,378,184)
                self.line(30,489,378,489)
                self.line(30,581,378,581)
            self.status_dot=self.dot(310,62,3.5,MUTE)
            self.status_text=self.text(321,62,'',12,MUTE,True)
        if status!=self.status:
            color=LIME if p.active else MUTE
            self.c.itemconfigure(self.status_text,text=status,fill='#505d68')
            for item in (self.status_text,self.status_dot):
                self.fade(item,color)
            self.status=status
        self.section('head',(profile,tuple(p.unavailable)),self.head,profile)
        info=[p.engine if compact else ('Буллет' if p.fast else 'Анализ')+'  ·  '+('Авто' if p.auto else 'Вручную')]
        if cfg['turbo'] and profile!='Ultra Bullet':
            info.append('Turbo')
        if p.elapsed is not None and cfg['latency']:
            info.append(str(p.elapsed)+' мс')
        if cfg['clock'] and p.seconds is not None and p.area and p.active:
            info.append(f'{p.seconds//60}:{p.seconds%60:02}')
        if p.games:
            info.append('№'+str(p.games))
        if self.change('stats',tuple(info)):
            self.text(18,62,' · '.join(info),12 if len(' · '.join(info))>37 else 13,MUTE,mono=True)
        if compact:
            if self.change('summary',p.message,tuple(p.result)):
                main=p.result[0] if p.result else None
                self.text(18,91,main.san+'   '+main.score if main else p.message[:48],14,FG,True,mono=bool(main))
                if main and main.reply:
                    self.text(388,91,main.reply.san,14,LIME,True,'e',True)
        else:
            self.section('engines',(p.engine,p.fast,profile,p.parameter()[1],p.threshold,p.sf_premove,p.premove_alpha),self.engines)
            self.section('board',(p.board,p.black,p.orientation,p.turn,p.site,p.source,p.last,p.palette),self.board)
            self.section('moves',(p.engine,profile,p.count,p.message,p.pending,p.active,p.black,p.board,tuple(p.result)),self.moves)
        self.section('actions',(p.active,bool(p.area),p.auto,tuple(p.unavailable)),self.actions)
        p.hits=self.hits

    def section(self,name,state,draw,*args):
        if self.change(name,*state):
            start=len(self.hits)
            draw(*args)
            setattr(self,name+'_hits',self.hits[start:])
        else:
            self.hits.extend(getattr(self,name+'_hits'))

    def head(self,profile):
        p=self.p
        self.button(14,12,175,36,'',lambda:preferences.settings(p),SELECT,r=10)
        for y,x in ((24,33),(30,40),(36,35)):
            self.line(27,y,45,y,color=LIME,width=1.5)
            self.dot(x,y,2.6,LIME)
            self.dot(x,y,1,SELECT)
        self.text(55,29,'Live',15,LIME,True)
        self.text(92,30,profile,12,FG,True)
        self.line(169,28,173,32,177,28,color=LIME)
        self.button(196,12,55,36,'⇄ F7' if 7 not in p.unavailable else '⇄',p.toggle_engine)
        self.button(258,12,34,36,'',p.compact)
        self.line(268,24,282,24,282,36,268,36,268,24,color=FG)
        self.line(268,28 if self.compact else 32,282,28 if self.compact else 32,color=FG)
        self.button(319,12,36,36,'',p.minimize,BG)
        self.line(331,31,343,31,color=FG,width=1.6)
        self.button(358,12,36,36,'',p.quit_all,BG)
        self.line(371,25,381,35,color=FG,width=1.7)
        self.line(381,25,371,35,color=FG,width=1.7)

    def engines(self):
        p=self.p
        self.segment(28,94,352,['Stockfish  19','Maia3  5M'],int(p.engine=='Maia3'),
                     lambda i:p.switch(('Stockfish','Maia3')[i]),40)
        self.segment(28,141,182,['Буллет','Анализ'],int(not p.fast),lambda i:p.mode(not i),36)
        maia=p.engine=='Maia3' or p.config_live['profile']=='Hybrid'
        value=p.parameter()[1]
        unit=' Elo' if maia else ' мс' if p.fast else ' ур.'
        self.box(220,141,160,36,WELL,10,EDGE)
        self.button(223,144,31,30,'−',lambda:p.adjust(-1),SUB,FG,18)
        self.button(255,144,90,30,str(value)+unit,p.edit_value,WELL,LIME,14,True)
        self.button(346,144,31,30,'+',lambda:p.adjust(1),SUB,FG,18)
        label=('≥ '+str(p.threshold)+'%' if p.threshold else 'Выкл') if maia else ('Выкл','Линия','Форс.')[p.sf_premove]
        self.text(30,208,'Премув',13,MUTE)
        self.button(96,194,88,28,label,lambda:p.edit_premove(False),size=12)
        self.text(194,208,'Непрозрачность',12,MUTE)
        self.button(306,194,74,28,str(p.premove_alpha)+'%',lambda:p.edit_premove(True),size=14,mono=True)

    def board(self):
        p=self.p
        self.box(28,259,120,120,WELL,10,'#414c59')
        if p.board:
            palette=p.palette if p.palette and p.source=='С экрана' else ('#95a2b3','#546174')
            for r in range(8):
                for f in range(8):
                    x,y=32+f*14,263+r*14
                    self.c.create_rectangle(*map(self.px,(x,y,x+14,y+14)),fill=palette[(r+f)%2],outline='',tags=self.tag)
                    piece=p.board.piece_at(square(r,f,p.black))
                    if piece:
                        for shift,ink in ([(1,BG),(0,'#ffffff')] if piece.color else [(0,'#10141b')]):
                            self.c.create_text(self.px(x+7),self.px(y+6+shift),text=' ♟♞♝♜♛♚'[piece.piece_type],
                               font=('Segoe UI Symbol',-self.px(14)),fill=ink,tags=self.tag)
            self.text(165,271,p.site if p.site and p.source=='С экрана' else p.source,12,MUTE,True)
            self.text(165,296,'Ход белых' if p.board.turn else 'Ход чёрных',18,FG,True)
            desc='Снизу '+('чёрные' if p.black else 'белые')
            if p.last and p.source=='С экрана':
                desc+='   ·   '+p.last.uci()
            self.text(165,321,desc,13,MUTE)
        else:
            for r in range(8):
                for f in range(8):
                    if (r+f)%2==0:
                        self.box(32+14*f,263+14*r,14,14,'#1e2630',2)
            for dx in (-1,1):
                for dy in (-1,1):
                    self.line(88+dx*18,319+dy*31,88+dx*31,319+dy*31,88+dx*31,319+dy*18,color=LIME,width=2)
            self.c.create_text(self.px(88),self.px(317),text='♞',font=('Segoe UI Symbol',-self.px(50)),fill=LIME,tags=self.tag)
            self.text(165,272,'РАСПОЗНАВАНИЕ',11,MUTE,True)
            self.text(165,296,'Доска не выбрана',17,FG,True)
            self.text(165,321,'Откройте Chess.com или Lichess',12,MUTE)
        self.button(165,343,215,34,'Скопировать FEN' if p.board else 'Пример задачи',p.copy_fen if p.board else p.demo)
        names={None:'Авто',True:'Чёрные',False:'Белые'}
        self.button(28,388,172,29,'Снизу  ·  '+names[p.orientation],p.flip,WELL,MUTE,12)
        self.button(208,388,172,29,'Ход  ·  '+names[p.turn],p.change_turn,WELL,MUTE,12)

    def moves(self):
        p=self.p
        main=p.result[0] if p.result else None
        ev=main.evaluation if main else None
        chances=p.engine=='Maia3' or (p.config_live['profile']=='Hybrid' and p.board and p.board.turn==p.black)
        self.text(30,465,'Шансы' if chances else 'Ходы',16,FG,True)
        self.text(116,466,'SF  '+(ev.label if ev else '…' if p.pending else '—'),15,LIME,True,mono=True)
        self.segment(257,449,123,['1','2','3'],p.count-1,lambda i:p.lines(i+1),32)
        finished=p.active and p.board and p.board.is_game_over()
        if finished:
            end='Мат  ·  Победа '+('чёрных' if p.board.turn else 'белых') if p.board.is_checkmate() else 'Ничья'
            self.text(204,534,end,17,FG,True,'center')
        elif not main:
            self.text(204,535,'Идёт расчёт…' if p.pending else 'Здесь появятся варианты ходов',13,MUTE,False,'center')
        for i,h in enumerate(p.result[:3] if not finished else []):
            u=h.move.uci()
            y=507+i*28
            color=arrow_color(h)
            self.dot(34,y,3.5,color)
            self.text(47,y,u[:2]+' → '+u[2:],14,FG,True,mono=True)
            self.text(126,y,h.san,12,MUTE,mono=True)
            self.text(182,y,LABEL[h.grade],11,color,True)
            if chances:
                self.text(302,y,h.score,13,color,True,'e',True)
                value=score_label(h.raw,p.board.turn) if h.raw is not None or p.pending else '—'
                self.text(380,y,'SF '+value,12,FG,True,'e',True)
            else:
                self.text(380,y,h.score,16,color,True,'e',True)
        note=p.message
        if main and note!='FEN скопирован.':
            if main.reply:
                prefix=('После '+main.san+' · ') if p.board.turn!=p.black else ''
                note=prefix+'Если '+main.reply.san+'   ·   '+main.reply.score
            elif ev:
                note=(('Последний · '+LABEL[ev.played]) if ev.played else ('Подсказка · '+LABEL[main.grade]))+'   /   SF за белых'
            elif p.engine=='Maia3':
                note='Stockfish считает…' if p.pending else 'Оценка Stockfish недоступна'
        if not p.board and not p.active and note.startswith('Откройте'):
            note='Оценка SF   ·   плюс за белых, минус за чёрных'
        self.text(30,598,note,12,MUTE,width=self.px(352))

    def actions(self):
        p=self.p
        if not self.compact:
            for x,w,title,cb in [(14,107,'Выделить',p.select),(129,80,'Найти',p.find),(217,62,'FEN',p.enter_fen)]:
                self.button(x,629,w,36,title,cb,SUB,FG,13,r=10)
            self.button(287,629,107,36,'',p.toggle_auto,SUB,r=10)
            self.text(300,647,'Авто',13,FG,True)
            self.box(346,639,34,16,LIME if p.auto else '#47505c',8)
            target=371 if p.auto else 355
            x=target if self.auto is None or self.auto==p.auto else 726-target
            self.auto=p.auto
            knob=self.dot(x,647,5.5,BG if p.auto else FG)
            self.slide=None
            if x!=target:
                self.slide=(knob,x,647,target,perf_counter())
                if self.timer is None:
                    self.timer=self.c.after(15,self.tick)
        y=110 if self.compact else 677
        start=bool(not p.active and (p.board or p.area))
        for x,w,label,number,cb,primary in [
                (14,219,'Обновить' if p.area else 'Найти доску',8,p.scan,not start),
                (243,151,'Пауза' if p.active else 'Пуск',9,p.pause,start)]:
            self.button(x,y,w,46,'',cb,LIME if primary else SUB,r=12)
            color=BG if primary else FG
            self.text(x+w/2-17,y+23,label,15,color,True,'center')
            if number not in p.unavailable:
                self.box(x+w-45,y+12,32,22,'#87cf49' if primary else '#394250',6)
                self.text(x+w-29,y+23,'F'+str(number),13,color,True,'center',True)

    def dismiss(self):
        if self.editor is not None:
            self.editor.destroy()
            self.editor=None
            self.c.focus_set()

    def edit(self,title,value,apply,limits=None):
        """Inline editor. The panel and engine event loops remain interactive."""
        self.dismiss()
        self.context=self.edit_context()
        px=self.px
        box=self.editor=tk.Frame(self.c,bg=CARD,highlightthickness=1,
                                 highlightbackground='#465743')
        y=5 if self.compact else (246 if limits is None else 82)
        box.place(x=px(14),y=px(y),width=px(380),height=px(152))
        title_label=tk.Label(box,text=title,bg=CARD,fg=FG,anchor='w',
                             font=('Segoe UI',-px(14),'bold'))
        title_label.place(x=px(15),y=px(9),width=px(350),height=px(24))
        field=tk.Entry(box,bg=WELL,fg=FG,insertbackground=LIME,relief='flat',
                       selectbackground=SELECT,selectforeground=LIME,
                       highlightbackground=EDGE,highlightcolor=LIME,highlightthickness=1,
                       font=('Consolas',-px(15)))
        field.place(x=px(16),y=px(39),width=px(346),height=px(35))
        field.insert(0,str(value))
        field.selection_range(0,'end')
        hint=tk.Label(box,text=(f'От {limits[0]} до {limits[1]}' if limits else 'Вставьте позицию из буфера обмена'),
                      font=('Segoe UI',-px(12)),bg=CARD,fg=MUTE,anchor='w')
        hint.place(x=px(14),y=px(76),width=px(350),height=px(22))

        def accept(event=None):
            data=field.get().strip()
            try:
                if limits:
                    data=int(data)
                    if not limits[0]<=data<=limits[1]:
                        raise ValueError()
                elif not chess.Board(data).is_valid():
                    raise ValueError()
            except ValueError:
                hint.configure(fg=LIME,text=(f'Введите целое число от {limits[0]} до {limits[1]}'
                                              if limits else 'Проверьте позицию и очередь хода в FEN'))
                field.focus_set()
                return
            self.dismiss()
            apply(data)

        for x,label,fn,fill,fg in [(16,'Отмена',self.dismiss,SUB,FG),(193,'Применить',accept,LIME,BG)]:
            btn=tk.Button(box,text=label,command=fn,bg=fill,fg=fg,relief='flat',bd=0,
                          activebackground=mix(fill,'#ffffff',.1),activeforeground=fg,
                          font=('Segoe UI',-px(13),'bold'),cursor='hand2')
            btn.place(x=px(x),y=px(105),width=px(169),height=px(32))
            btn.bind('<Enter>',lambda e,c=fill:e.widget.configure(bg=mix(c,'#ffffff',.08)))
            btn.bind('<Leave>',lambda e,c=fill:e.widget.configure(bg=c))
        field.bind('<Return>',accept)
        field.bind('<KP_Enter>',accept)
        box.bind('<Escape>',lambda e:self.dismiss())
        field.bind('<Escape>',lambda e:self.dismiss())
        field.focus_set()
        self.motion(None)

    def edit_context(self):
        p=self.p
        return p.engine,p.fast,p.config_live['profile'],p.config_live['compact']
