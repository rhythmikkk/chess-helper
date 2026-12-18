from concurrent.futures import ThreadPoolExecutor
from time import perf_counter
import ctypes
from threading import Event
from windows import blit_rgb,prepare_rgb,transition_rate
import json
import re
import tkinter as tk
from copy import deepcopy
from functools import lru_cache
from PIL import Image,ImageDraw,ImageFilter,ImageFont,ImageTk
from pathlib import Path
from live import DEFAULTS,MODES
from review import COLORS
from vision import HERE

FILE=(HERE.parent if HERE.name=='runtime' else HERE)/'settings.json'
LIMITS={'elo':(0,5000),'depth':(6,24),'budget':(20,500),'count':(1,3),'threshold':(0,100),
        'premove_alpha':(0,100),'sf_premove':(0,2),'chain':(1,3)}
FIELDS=['engine','elo','depth','budget','count','threshold','premove_alpha','sf_premove','fast','auto']
CHOICES={'profile':MODES,'targets':('Стрелки','Поля','Оба'),'engine':('Stockfish','Maia3')}


def restore(panel):
    try:
        data=json.loads(FILE.read_text(encoding='utf8'))
    except (ValueError,OSError):
        return
    if not isinstance(data,dict):
        return
    for key in FIELDS+list(DEFAULTS):
        value=data.get(key)
        default=getattr(panel,key,None) if key in FIELDS else DEFAULTS[key]
        if type(value)!=type(default):
            continue
        if key in LIMITS and not LIMITS[key][0]<=value<=LIMITS[key][1]:
            continue
        if key in CHOICES and value not in CHOICES[key]:
            continue
        if type(value)==list:
            if len(value)!=4:
                continue
            if key=='colors':
                if not all(isinstance(v,str) and re.fullmatch('(?:#[0-9a-fA-F]{6})?',v) for v in value):
                    continue
            elif not all(type(v)==int and (40<=v<=250 if key=='widths' else 0<=v<=100) for v in value):
                continue
        if key in FIELDS:
            setattr(panel,key,value)
        else:
            panel.config_live[key]=value
    pos=data.get('position')
    if isinstance(pos,list) and len(pos)==2 and all(type(n)==int for n in pos):
        panel.saved_position=pos


def save(panel):
    if panel.testing:
        return
    data={k:getattr(panel,k) for k in FIELDS}
    data.update(panel.config_live)
    data['position']=[panel.winfo_rootx(),panel.winfo_rooty()]
    try:
        tmp=FILE.with_suffix('.tmp')
        tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
        tmp.replace(FILE)
    except OSError:
        panel.message='Не удалось сохранить настройки'


W,H=576,628
BG='#12151c'
CARD='#1c212c'
HOVER='#252d39'
LINE='#2c3340'
FG='#f5f7fb'
MUTED='#a6b0c1'
LIME='#a4ed60'
DARK='#15210d'
TABS=('Основные','Подсказки','Стрелки')
DESCRIPTIONS=(
    'Обычная игра с выбранным движком',
    'Maia3 прогнозирует ход, Stockfish ищет ответ',
    'Вероятные ходы игроков выбранного рейтинга',
    'Приоритет шахов и взятий при близких оценках',
    'Осторожные ходы и проверка риска премува',
    'Одна стрелка и 20 мс на поиск без премувов',
    'Подсказки в критических и тактических позициях')
SWATCHES=('#b4ff38','#00e6dc','#59c4ff','#a78bfa','#e284ff','#ff647a','#ffac49','#ffdf5a','#ffffff')
AUTO=(COLORS['best'],COLORS['excellent'],COLORS['inaccuracy'],COLORS['premove'])


@lru_cache(maxsize=60)
def face(size,weight):
    return ImageFont.truetype(('segoeui.ttf','seguisb.ttf','segoeuib.ttf','seguisym.ttf','consolab.ttf')[weight],size)


class SettingsView:
    """Resolution-independent drawing and hit testing, shared with the UI tests."""
    def __init__(self,config,scale=1):
        self.cfg=deepcopy(config)
        self.scale=scale
        self.ratio=2 if scale<=1.5 else 3
        self.tab=self.arrow=0
        self.menu=False
        self.hover=self.focus=None
        self.controls={}
        self.rgb=False

    def p(self,n):
        return round(n*self.ratio)

    def xy(self,*args):
        return tuple(self.p(n) for n in args)

    def rect(self,x,y,w,h,fill,r=10,edge=None):
        self.d.rounded_rectangle(self.xy(x,y,x+w,y+h),self.p(r),fill,edge,width=self.ratio)

    def line(self,coords,color,width=1):
        self.d.line(self.xy(*coords),fill=color,width=self.p(width),joint='curve')

    def txt(self,x,y,s,size=14,color=FG,weight=0,anchor='lm'):
        self.d.text(self.xy(x,y),s,font=face(self.p(size),weight),fill=color,anchor=anchor)

    def dot(self,x,y,r,color):
        self.d.ellipse(self.xy(x-r,y-r,x+r,y+r),fill=color)

    def hit(self,key,x,y,w,h):
        self.controls[key]=(x,y,w,h)
        return key==self.hover

    def target(self,x,y):
        for key,(a,b,w,h) in reversed(self.controls.items()):
            if a<=x<a+w and b<=y<b+h:
                return key

    def button(self,key,x,y,w,h,label,primary=False):
        hot=self.hit(key,x,y,w,h)
        self.rect(x,y,w,h,('#b9fb7d' if hot else LIME) if primary else ('#343d4c' if hot else '#262d39'),9)
        self.txt(x+w/2,y+h/2-1,label,14,DARK if primary else FG,2 if primary else 1,'mm')

    def toggle(self,k,title,x,y,w,desc=None,locked=False):
        h=62 if desc else 47
        hot=not locked and self.hit(k,x,y,w,h)
        if hot:
            self.rect(x+3,y+3,w-6,h-6,HOVER,9)
        active=self.cfg[k] and not locked
        self.txt(x+17,y+(18 if desc else h/2-1),title,14,MUTED if locked else FG,1)
        if desc:
            self.txt(x+17,y+40,desc,12,MUTED)
        tx,ty=x+w-55,y+h/2
        self.toggles[k]=(tx,ty,active)
        self.rect(tx,ty-10,38,20,LIME if active else '#424b5b',10)
        self.dot(tx+(28 if active else 10),ty,7,DARK if active else '#dde3eb')

    def segments(self,k,x,y,w,names,values,current):
        self.rect(x,y,w,40,'#0e1117',10,LINE)
        step=(w-8)/len(names)
        for i,(name,value) in enumerate(zip(names,values)):
            t=x+4+step*i
            hot=self.hit((k,value),t,y,step,40)
            on=value==current
            if on or hot:
                self.rect(t,y+4,step-1,32,'#33452d' if on else HOVER,7)
            self.txt(t+step/2,y+19,name,13,LIME if on else (FG if hot else MUTED),1,'mm')

    def header(self):
        self.rect(24,18,38,38,'#283922',11)
        for y,u in ((30,39),(37,48),(44,41)):
            self.line((33,y,53,y),LIME,1.6)
            self.dot(u,y,3,LIME)
            self.dot(u,y,1,'#283922')
        self.txt(74,35,'Настройки Live',21,FG,2)
        if self.hit('close',518,19,34,34):
            self.rect(518,19,34,34,HOVER,9)
        self.line((530,31,540,41),MUTED,1.8)
        self.line((540,31,530,41),MUTED,1.8)
        self.line((0,105,W,105),LINE)
        for i,(x,w) in enumerate(TAB_RECTS):
            hot=self.hit(('tab',i),x-6,64,w+12,42)
            self.txt(x,82,TABS[i],15,LIME if i==self.tab else (FG if hot else MUTED),1)
            if i==self.tab:
                self.rect(x,103,w,2,LIME,1)

    def general(self):
        profile=self.cfg['profile']
        hot=self.hit('profile',24,125,528,108)
        self.rect(24,125,528,108,'#202a28' if hot else '#1c2526',14,'#42573e' if hot else '#304238')
        for col in range(5):
            for row in range(4):
                if (col+row)%2==0:
                    self.rect(414+col*26,127+row*26,26,26,('#202b2a','#23312b','#293b2f','#2d4032','#324637')[col],3)
        self.txt(479,172,'♞',82,'#a4ed60',3,'mm')
        self.txt(43,147,'ПРОФИЛЬ ИГРЫ',11,'#abbfad',2)
        self.txt(42,176,profile,24,FG,2)
        cx=54+face(self.p(24),2).getlength(profile)/self.ratio
        self.line((cx,175,cx+5,180,cx+10,175),LIME,2)
        self.txt(43,209,DESCRIPTIONS[MODES.index(profile)],13,'#c1cdc8')
        self.txt(25,257,'Расчёт ходов',15,FG,1)
        self.rect(24,277,528,124,CARD,13)
        ultra=profile=='Ultra Bullet'
        self.toggle('turbo','Turbo',24,277,528,'Активен лимит Ultra Bullet · 20 мс' if ultra else '35 мс на поиск и более частое обновление доски',ultra)
        self.line((41,339,535,339),LINE)
        self.toggle('predict','Предрасчёт ответов',24,339,528,'Движок готовит варианты, пока соперник думает',ultra or profile=='Tactical')
        self.txt(25,428,'Интерфейс',15,FG,1)
        self.rect(24,448,528,94,CARD,13)
        self.toggle('latency','Задержка',24,448,264)
        self.toggle('compact','Мини-панель',288,448,264)
        self.line((41,495,535,495),LINE)
        self.toggle('clock','Часы на доске',24,495,264)
        self.button('pick',305,502,229,32,'Выделить область часов')

    def hints(self):
        self.txt(25,140,'Показывать ходы',15,FG,1)
        self.txt(375,140,'Ходов в цепочке',15,FG,1)
        self.segments('targets',24,161,330,CHOICES['targets'],CHOICES['targets'],self.cfg['targets'])
        self.segments('chain',374,161,178,['1','2','3'],(1,2,3),self.cfg['chain'])
        self.txt(25,233,'На доске',15,FG,1)
        self.rect(24,254,528,141,CARD,13)
        for i,(key,name) in enumerate([('threats','Угрозы взятия'),('mate','Угроза мата'),('critical','Критический ход'),
                                       ('guard','Риск премува'),('ghost','Фигура-призрак'),('dynamic','Динамическая яркость')]):
            if i in (2,4):
                self.line((41,254+i//2*47,535,254+i//2*47),LINE)
            self.toggle(key,name,24+i%2*264,254+i//2*47,264)
        self.rect(24,418,528,124,'#1d222d',13)
        self.txt(42,442,'Проверка премувов',15,'#cda5ff',1)
        self.txt(42,470,'Программа проверяет ответ на все легальные ходы соперника.',14,MUTED)
        self.txt(42,493,'Число в цепочке задаёт длину подсказки на доске.',14,MUTED)
        self.txt(42,516,'В профиле Safe проверка риска включена всегда.',14,MUTED)

    def preview(self,tint):
        i=self.arrow
        img=Image.new('RGB',self.xy(528,132),'#242c37')
        pen=ImageDraw.Draw(img)
        for row in range(2):
            for col in range(8):
                if (row+col)%2:
                    pen.rectangle(self.xy(66*col,66*row,66*(col+1),66*(row+1)),'#374252')
        for x,y,glyph in [(34,33,'♟'),(100,33,'♟'),(100,99,'♜'),(164,99,'♙'),(493,33,'♟'),(427,99,'♙')]:
            pen.text(self.xy(x,y-5),glyph,fill='#76869b',font=face(self.p(44),3),anchor='mm')
        pen.text(self.xy(230,93),'♞',fill='#f1f5f8',font=face(self.p(51),3),anchor='mm')
        mask=Image.new('L',img.size)
        pen=ImageDraw.Draw(mask)
        width=self.cfg['widths'][i]/100*(4 if not i else 3)
        for k in range(9):
            def pos(t):
                return self.xy(249+105*t,89-52*t)
            pen.line((pos(k/9),pos((k+(.61 if i==3 else 1.05))/9)),255,self.p(width))
        pen.polygon(self.xy(365,32,345,33,353,49),255)
        alpha=mask.filter(ImageFilter.GaussianBlur(self.p(6))).point(lambda v:v*self.cfg['glows'][i]/60)
        alpha.paste(255,mask=mask)
        img.paste(tint,(0,0,*img.size),alpha)
        corners=Image.new('L',img.size)
        ImageDraw.Draw(corners).rounded_rectangle((0,0,img.width-1,img.height-1),self.p(12),255)
        self.image.paste(img,self.xy(24,184),corners)

    def arrows(self):
        i=self.arrow
        self.segments('arrow',24,125,528,['Первая','Вторая','Третья','Премув'],range(4),i)
        own=self.cfg['colors'][i]
        color=own or AUTO[i]
        self.preview(color)
        if self.rgb:
            self.txt(25,344,'Свой цвет',15,FG,1)
            self.txt(151,344,color.upper(),14,MUTED,1)
            self.button('custom',446,328,106,32,'К палитре')
            self.rect(24,375,528,167,CARD,13)
            for j,(name,shade) in enumerate(zip(('Красный','Зелёный','Синий'),('#ff6e7c','#7ce69e','#68adff'))):
                y=405+j*54
                v=bytes.fromhex(color[1:])[j]
                self.txt(42,y-1,name,14,FG,1)
                self.hit('rgb'+str(j),152,y-17,302,34)
                self.rect(160,y-2,286,4,'#3b4554',2)
                x=160+286*v/255
                if v:
                    self.rect(160,y-2,x-160,4,shade,2)
                self.dot(x,y,7,shade)
                self.rect(469,y-15,66,30,'#12171f',7)
                self.txt(502,y-1,str(v),14,FG,4,'mm')
            return
        self.txt(25,344,'Цвет стрелки',15,FG,1)
        self.txt(552,344,('По оценке хода' if i!=3 else 'По умолчанию') if not own else own.upper(),13,MUTED,1,'rm')
        self.button('auto',24,365,82,32,'Авто',not own)
        for j,c in enumerate(SWATCHES):
            x=138+j*44
            hot=self.hit(('swatch',c),x-19,362,38,38)
            if hot or own.lower()==c:
                self.dot(x,381,16,FG if not hot else MUTED)
                self.dot(x,381,14,BG)
            self.dot(x,381,11,c)
        self.button('custom',510,365,42,32,'+')
        self.rect(24,418,528,124,CARD,13)
        for row,(k,name,low,high) in enumerate([('widths','Толщина',40,250),('glows','Свечение',0,100)]):
            y=450+row*60
            value=self.cfg[k][i]
            hot=self.hit(k,152,y-17,302,34)
            self.txt(42,y-1,name,14,FG,1)
            xx=160+286*(value-low)/(high-low)
            self.rect(160,y-2,286,4,'#3b4554',2)
            if xx>160:
                self.rect(160,y-2,xx-160,4,LIME,2)
            if hot:
                self.dot(xx,y,12,'#486137')
            self.dot(xx,y,7,LIME)
            self.rect(469,y-15,66,30,'#12171f',7)
            self.txt(502,y-1,str(value)+'%',14,FG,4,'mm')

    def draw(self):
        self.toggles={}
        self.controls={}
        self.image=Image.new('RGB',self.xy(W,H),BG)
        self.d=ImageDraw.Draw(self.image)
        self.header()
        (self.general,self.hints,self.arrows)[self.tab]()
        self.line((0,562,W,562),LINE)
        if self.tab==2:
            self.button('reset',24,577,150,36,'Сброс стрелок')
        self.button('cancel',297,577,100,36,'Отмена')
        self.button('apply',407,577,145,36,'Применить',True)
        if self.menu:
            self.controls={}
            self.rect(24,122,528,420,'#242a36',14,'#455162')
            for j,name in enumerate(MODES):
                y=126+j*59
                hot=self.hit(('mode',name),28,y,520,59)
                on=self.cfg['profile']==name
                if on or hot:
                    self.rect(30,y+1,516,56,'#2d402a' if on else '#343c4b',9)
                self.txt(45,y+16,name,15,LIME if on else FG,1)
                self.txt(45,y+38,DESCRIPTIONS[j],13,MUTED)
                if on:
                    self.line((508,y+29,514,y+35,526,y+22),LIME,2)
        if self.focus in self.controls:
            x,y,w,h=self.controls[self.focus]
            self.rect(x+1,y+1,w-2,h-2,None,7,LIME)
        self.d.rectangle((0,0,self.image.width-1,self.image.height-1),outline='#333b48',width=self.ratio)
        return self.image.resize((round(W*self.scale),round(H*self.scale)),Image.Resampling.LANCZOS)


TAB_RECTS=((24,82),(137,86),(254,71))


def draw_view(view):
    return view.draw(),view.controls,view.tab,view.toggles


def transition_frame(old,new,old_tab,new_tab,scale,changes,t):
    """Compose on the image worker. Only the final upload touches Tk."""
    if t>=1:
        return new
    t=t*t*(3-2*t)
    if old_tab==new_tab:
        result=Image.blend(old,new,t)
        if changes:
            draw=ImageDraw.Draw(result)
            for x,y,on in changes:
                f=t if on else 1-t
                dot=x+10+18*f
                bounds=tuple(round(n*scale) for n in (x,y-10,x+38,y+10))
                track=tuple(round(a+(b-a)*f) for a,b in zip((66,75,91),(164,237,96)))
                draw.rounded_rectangle(bounds,round(10*scale),track)
                draw.ellipse(tuple(round(n*scale) for n in (dot-7,y-7,dot+7,y+7)),DARK if f>.5 else FG)
        return result
    width,height=new.size
    top,bottom=round(108*scale),round(561*scale)
    direction=1 if new_tab>old_tab else -1
    rect=(0,top,width,bottom)
    result=old.copy()
    result.paste(Image.blend(old.crop((0,0,width,top)),new.crop((0,0,width,top)),t))
    footer=(0,bottom,width,height)
    result.paste(Image.blend(old.crop(footer),new.crop(footer),t),(0,bottom))
    outgoing=Image.new('RGB',(width,bottom-top),BG)
    incoming=outgoing.copy()
    outgoing.paste(old.crop(rect),(-round(12*t*scale*direction),0))
    incoming.paste(new.crop(rect),(round(12*(1-t)*scale*direction),0))
    result.paste(Image.blend(outgoing,incoming,t),(0,top))
    draw=ImageDraw.Draw(result)
    x,w=TAB_RECTS[old_tab]
    end,span=TAB_RECTS[new_tab]
    x+=t*(end-x)
    w+=t*(span-w)
    draw.rectangle((round(3*scale),round(100*scale),width-round(3*scale),round(107*scale)),BG)
    draw.line((2,round(105*scale),width-3,round(105*scale)),LINE,max(1,round(scale)))
    draw.rounded_rectangle(tuple(round(n*scale) for n in (x,103,x+w,105)),radius=2,fill=LIME)
    return result


def play_transition(hwnd,animation,stop):
    """The worker owns timing and intermediate frames. Tk retains the final page."""
    old,target,source,dest,scale,changes=animation
    hz=transition_rate(hwnd) if source!=dest else 60
    slots=round((.20 if source!=dest else .12)*hz)
    duration=slots/hz
    start=perf_counter()
    # Read the clock after each presentation so a late frame never queues work.
    period=1/hz
    slot=1
    while not stop.is_set():
        deadline=start+slot*period
        t=slot*period/duration
        if slot>=slots:
            break
        frame=prepare_rgb(transition_frame(*animation,t))
        if stop.wait(max(0,deadline-perf_counter())):
            return target
        if not blit_rgb(hwnd,frame):
            break
        slot=max(slot+1,int((perf_counter()-start)/period)+1)
    if not stop.is_set():
        final=prepare_rgb(target)
        if not stop.wait(max(0,start+duration-perf_counter())):
            blit_rgb(hwnd,final)
    return target


class Settings(SettingsView):
    def __init__(self,panel):
        self.panel=panel
        self.initial=deepcopy(panel.config_live)
        win=self.win=tk.Toplevel(panel)
        try:
            self.build(panel,win)
        except Exception:
            win.destroy()
            raise

    def build(self,panel,win):
        win.withdraw()
        win.title('Chess Helper · Настройки Live')
        win.transient(panel)
        win.overrideredirect(True)
        win.attributes('-topmost',True)
        sw,sh=win.winfo_screenwidth(),win.winfo_screenheight()
        scale=min(max(1,win.winfo_fpixels('1i')/96),(sw-24)/W,(sh-72)/H)
        super().__init__(panel.config_live,scale)
        w,h=round(W*scale),round(H*scale)
        left=panel.winfo_rootx()-w-16
        right=panel.winfo_rootx()+panel.width+16
        x=right if right+w<=sw-4 or left<4 and right+w-sw < -left else left
        y=panel.winfo_rooty()+(panel.height-h)//2
        x=max(4,min(sw-w-4,x))
        y=max(4,min(sh-h-52,y))
        win.geometry(f'{w}x{h}+{x}+{y}')
        self.canvas=tk.Canvas(win,width=w,height=h,bg=BG,highlightthickness=0)
        self.canvas.pack()
        self.item=self.canvas.create_image(0,0,anchor='nw')
        self.drag=self.job=self.hover_job=None
        self.worker=ThreadPoolExecutor(1,thread_name_prefix='LiveUI')
        self.ready=self.dragging=False
        self.pages={}
        self.stop=Event()
        self.precise=self.hover_dirty=False
        self.frame=self.animation=self.task=None
        self.refresh()
        for event,method in [('<Motion>',self.motion),('<Button-1>',self.press),
                             ('<B1-Motion>',self.move),('<ButtonRelease-1>',self.release)]:
            self.canvas.bind(event,method)
        win.bind('<KeyPress>',self.key)
        win.protocol('WM_DELETE_WINDOW',self.cancel)
        win.bind('<Destroy>',self.destroyed)
        self.canvas.bind('<Leave>',self.motion)

    def show(self):
        if not self.ready:
            return
        self.win.deiconify()
        self.win.lift()
        self.win.focus_set()

    def destroyed(self,event):
        if event.widget is self.win:
            self.stop.set()
            self.cancel_hover()
            if self.job is not None:
                self.win.after_cancel(self.job)
                self.job=None
            self.clock(False)
            self.worker.shutdown(wait=False,cancel_futures=True)
            if getattr(self.panel,'live_window',None) is self:
                self.panel.live_window=None

    def clock(self,enable):
        # Balance each request, including when a window closes mid-transition.
        if self.precise==enable:
            return
        if enable:
            self.precise=ctypes.windll.winmm.timeBeginPeriod(1)==0
        else:
            ctypes.windll.winmm.timeEndPeriod(1)
            self.precise=False

    def snapshot(self):
        view=SettingsView(self.cfg,self.scale)
        for name in ('tab','arrow','menu','hover','focus','rgb'):
            setattr(view,name,getattr(self,name))
        return view

    def page(self,view):
        # Only cache the three neutral tab pages. Active tab hover is invisible.
        if view.menu or view.focus or view.rgb or view.hover not in (None,('tab',view.tab)):
            return self.worker.submit(draw_view,view)
        key=(view.cfg,view.arrow)
        cached=self.pages.get(view.tab)
        if cached and cached[0]==key:
            return cached[1]
        task=self.worker.submit(draw_view,view)
        self.pages[view.tab]=(key,task)
        return task

    def refresh(self):
        self.dirty=True
        if self.job is None:
            self.job=self.win.after_idle(self.pump)

    def pump(self):
        self.job=None
        try:
            self.advance()
        finally:
            if self.job is None:
                self.clock(False)

    def advance(self):
        if self.dirty:
            self.stop.set()
            self.clock(True)
            if self.task and not self.task.done() and all(task is not self.task for _,task in self.pages.values()):
                self.task.cancel()
            self.dirty=False
            self.animation=None
            self.task=self.page(self.snapshot())
        if not self.task.done():
            self.job=self.win.after(6 if self.animation else 2,self.pump)
            return
        if self.animation is None:
            target,self.controls,tab,toggles=self.task.result()
            if self.frame is None or self.drag is not None or self.dragging or target is self.frame:
                self.frame=target
            else:
                changes=[v for k,v in toggles.items() if k in self.shown_toggles and v!=self.shown_toggles[k]]
                self.animation=(self.frame,target,self.shown_tab,tab,self.scale,changes)
                self.stop=Event()
            self.shown_tab,self.shown_toggles=tab,toggles
            if self.animation:
                self.task=self.worker.submit(play_transition,self.canvas.winfo_id(),self.animation,self.stop)
                self.job=self.win.after(8,self.pump)
                return
        else:
            self.frame=self.task.result()
        if not self.ready:
            self.photo=ImageTk.PhotoImage(self.frame,master=self.win)
            self.canvas.itemconfigure(self.item,image=self.photo)
            self.ready=True
            self.show()
            for tab in range(3):
                if tab!=self.tab:
                    view=self.snapshot()
                    view.tab=tab
                    view.hover=None
                    self.page(view)
        else:
            self.photo.paste(self.frame)
        self.animation=self.task=None
        self.dragging=False
        if self.hover_dirty:
            self.hover_dirty=False
            self.refresh()

    def cancel_hover(self):
        if self.hover_job is not None:
            self.win.after_cancel(self.hover_job)
            self.hover_job=None

    def hover_tab(self):
        self.hover_job=None
        self.refresh()

    def motion(self,e):
        key=self.target(e.x/self.scale,e.y/self.scale)
        if self.hover!=key:
            self.cancel_hover()
            self.hover=key
            self.canvas.configure(cursor='hand2' if key else '')
            if self.tab!=getattr(self,'shown_tab',None) or (self.animation and self.animation[2]!=self.animation[3]):
                self.hover_dirty=True
            elif isinstance(key,tuple) and key[0]=='tab' and key[1]!=self.tab:
                # Don't queue a full hover render ahead of a tab click.
                self.hover_job=self.win.after(70,self.hover_tab)
            else:
                self.refresh()

    def press(self,e):
        self.cancel_hover()
        self.focus=None
        k=self.target(e.x/self.scale,e.y/self.scale)
        if k in ('widths','glows','rgb0','rgb1','rgb2'):
            self.dragging=True
            self.drag=k
            self.move(e)
        elif k is not None:
            self.action(k)
        elif self.menu:
            self.menu=False
            self.refresh()
        elif e.y/self.scale<64:
            self.drag=(e.x,e.y)

    def move(self,e):
        if isinstance(self.drag,tuple):
            x,y=e.x_root-self.drag[0],e.y_root-self.drag[1]
            self.win.geometry(f'+{max(0,x)}+{max(0,y)}')
        elif self.drag:
            t=max(0,min(1,(e.x/self.scale-160)/286))
            lo,hi=self.limits(self.drag)
            self.set_value(self.drag,round(lo+(hi-lo)*t))
            self.refresh()

    def limits(self,key):
        if key.startswith('rgb'):
            return 0,255
        return (40,250) if key=='widths' else (0,100)

    def rgb_values(self):
        color=self.cfg['colors'][self.arrow] or AUTO[self.arrow]
        return bytearray.fromhex(color[1:])

    def set_value(self,key,value):
        if key.startswith('rgb'):
            vals=self.rgb_values()
            vals[int(key[-1])]=value
            self.cfg['colors'][self.arrow]='#'+vals.hex()
        else:
            self.cfg[key][self.arrow]=value

    def release(self,e):
        self.drag=None

    def key(self,e):
        k=e.keysym
        if k=='Escape':
            if self.menu or self.rgb:
                self.menu=False
                self.rgb=False
                self.focus=None
                self.refresh()
            else:
                self.cancel()
        elif k=='Tab':
            keys=list(self.controls)
            step=-1 if e.state&1 else 1
            self.focus=keys[(keys.index(self.focus)+step)%len(keys)] if self.focus in keys else keys[0]
            self.refresh()
        elif k in ('Return','space'):
            self.action(self.focus or ('profile' if self.menu else 'apply'))
        elif k in ('Left','Right') and self.focus in ('widths','glows','rgb0','rgb1','rgb2'):
            low,high=self.limits(self.focus)
            old=self.rgb_values()[int(self.focus[-1])] if self.focus.startswith('rgb') else self.cfg[self.focus][self.arrow]
            self.set_value(self.focus,max(low,min(high,old+(1 if k=='Right' else -1))))
            self.refresh()
        return 'break'

    def action(self,k):
        if k in ('close','cancel'):
            return self.cancel()
        if k in ('apply','pick'):
            # The panel can change the engine, compact mode or profile while editing.
            self.panel.config_live.update({key:v for key,v in self.cfg.items()
                                           if v!=self.initial[key]})
            self.cancel()
            self.panel.apply_live()
            save(self.panel)
            if k=='pick':
                self.panel.pick_clock()
            return
        if isinstance(k,tuple):
            name,value=k
            if name=='tab':
                self.tab=value
                self.rgb=False
            elif name=='mode':
                self.cfg['profile']=value
                self.menu=False
            elif name=='arrow':
                self.arrow=value
            elif name=='swatch':
                self.cfg['colors'][self.arrow]=value
            else:
                self.cfg[name]=value
        elif k=='profile':
            self.menu=not self.menu
        elif k=='reset':
            for field in ('colors','widths','glows'):
                self.cfg[field]=DEFAULTS[field][:]
        elif k=='auto':
            self.cfg['colors'][self.arrow]=''
        elif k=='custom':
            self.rgb=not self.rgb
        elif k in self.cfg and type(self.cfg[k]) is bool:
            self.cfg[k]=not self.cfg[k]
        self.refresh()

    def cancel(self):
        self.win.destroy()


def settings(panel):
    if panel.grab_current():
        return
    if getattr(panel,'live_window',None) is None:
        panel.live_window=Settings(panel)
    else:
        panel.live_window.show()
    return panel.live_window
