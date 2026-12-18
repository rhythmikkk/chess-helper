import ctypes
from ctypes import wintypes
import tkinter as tk
import math
from PIL import Image,ImageDraw,ImageGrab,ImageFilter,ImageFont
from pathlib import Path
from functools import lru_cache
from review import COLORS as QUALITY
import chess
from windows import Layer, Surface, pin_handle, user

STYLE=dict(widths=[100]*4,glows=[52]*4,colors=['']*4,targets='Стрелки')
COLORS = ('#a4ed60', '#57d5ff', '#ce9bff')


def pin(window,force=False):
    if window.winfo_ismapped() and window.state()=='normal':
        pin_handle(user.GetAncestor(window.winfo_id(),2),force)


class Capture:
    def __init__(self):
        self.surface=None

    def __call__(self,area=None):
        if not area:
            return ImageGrab.grab(all_screens=True,include_layered_windows=False)
        x,y,s=area
        try:
            if not self.surface or self.surface.size!=s:
                self.close()
                self.surface=Surface(s)
            return self.surface.read(x,y)
        except OSError:
            self.close()
            return ImageGrab.grab(bbox=(x,y,x+s,y+s),all_screens=True,include_layered_windows=False)

    def close(self):
        if self.surface:
            self.surface.close()
            self.surface=None


def desktop():
    return tuple(user.GetSystemMetrics(i) for i in (76,77,78,79))


def dock_position(area,bounds,width,height,lichess=False):
    """Keep the controls beside the playing area in physical desktop pixels."""
    x,y,s=area
    left,top,w,h=bounds
    frame_w,frame_h=width,height
    gap=max(10,round(.03*s))
    right=left+w-frame_w-4
    if lichess:
        # Below the game details, leaving the move list on the right free.
        px=min(x-frame_w-gap,round(x-.245*s-frame_w/2))
        if x-left<frame_w+gap and x+s+gap<=right:
            px=x+s+gap
        py=round(y+.19*s)
    else:
        # Centre the controls in the Chess.com sidebar.
        px=max(x+s+gap,round(x+s*1.204-frame_w/2))
        if min(px,right)<x+s+4 and x-left>=frame_w+gap:
            px=x-frame_w-gap
        py=round(y+.522*s-frame_h/2)
    return max(left+4,min(px,right)),max(top+4,min(py,top+h-frame_h-56))


def place(window,x,y,w,h):
    window.geometry(f'{w}x{h}+{x}+{y}')
    window.update_idletasks()
    hwnd=user.GetAncestor(window.winfo_id(),2)
    user.SetWindowPos(hwnd,-1,int(x),int(y),int(w),int(h),0x0010)
    return hwnd


def center(sq,black,size):
    f,r=chess.square_file(sq),chess.square_rank(sq)
    return ((7-f if black else f)+.5)*size/8, ((r if black else 7-r)+.5)*size/8


def geometry(size,move,black,primary,width=1):
    x,y=center(move.from_square,black,size)
    ex,ey=center(move.to_square,black,size)
    dx,dy=ex-x,ey-y
    d=math.hypot(dx,dy)
    a,b=dx/d,dy/d
    cell=size/8
    w=cell*(.044 if primary else .034)*width
    head=cell*(.235 if primary else .195)
    ox,oy=ex-a*head,ey-b*head
    points=[(x-b*w/2,y+a*w/2),(ox-b*w/2,oy+a*w/2),
            (ox-b*head*.59,oy+a*head*.59),(ex,ey),
            (ox+b*head*.59,oy-a*head*.59),(ox+b*w/2,oy-a*w/2),
            (x+b*w/2,y-a*w/2)]
    r=.038*cell
    return points,(x-r,y-r,x+r,y+r)


def color(hexcode,opacity):
    alpha=max(0,min(255,round(opacity*255)))
    return tuple(round(v*alpha/255) for v in bytes.fromhex(hexcode[1:]))+(alpha,)


def arrow_color(hint):
    return QUALITY.get(hint.grade,QUALITY[''])


def reply_offset(size,hints,hint,black):
    """Keep collinear reply arrows alongside the current suggestions."""
    if hint.grade!='premove':
        return 0,0
    x,y=center(hint.move.from_square,black,size)
    u,v=center(hint.move.to_square,black,size)
    dx,dy=u-x,v-y
    length=math.hypot(dx,dy)
    for other in hints:
        if other.grade=='premove':
            continue
        ts=[]
        for sq in (other.move.from_square,other.move.to_square):
            a,b=center(sq,black,size)
            if abs((a-x)*dy-(b-y)*dx)>1e-4:
                break
            ts.append(((a-x)*dx+(b-y)*dy)/length**2)
        if len(ts)==2 and max(ts)>0 and min(ts)<1:
            gap=size*.016
            return -dy*gap/length,dx*gap/length
    return 0,0


def paint(size,hints,black,mask=False):
    im=Image.new('L' if mask else 'RGBa',(size,size),0)
    draw=ImageDraw.Draw(im)
    order=sorted(reversed(range(len(hints))),key=lambda i:hints[i].grade=='premove')
    for i in order:
        hint=hints[i]
        k=3 if hint.grade=='premove' else min(i,2)
        points,dot=geometry(size,hint.move,black,i==0,STYLE['widths'][k]/100)
        tint=STYLE['colors'][k] or arrow_color(hint)
        if i==0 and hint.live and hint.live.unique:
            tint='#ffcf32'
        if k!=3 and STYLE['targets']!='Стрелки':
            tx,ty=center(hint.move.to_square,black,size)
            r=size*.056
            draw.rounded_rectangle((tx-r,ty-r,tx+r,ty+r),radius=r*.2,
                outline=255 if mask else color(tint,hint.opacity),width=max(2,int(size*.005)))
            if STYLE['targets']=='Поля':
                continue
        sx,sy=reply_offset(size,hints,hint,black)
        if mask:
            draw.polygon([(x+sx,y+sy) for x,y in points],255)
            draw.ellipse(tuple(a+b for a,b in zip(dot,(sx,sy,sx,sy))),255)
            continue
        # Blur only a narrow strip in arrow-local coordinates.
        x,y=center(hint.move.from_square,black,size)
        u,v=center(hint.move.to_square,black,size)
        length=math.hypot(u-x,v-y)
        pad=max(8,round(size*.027))
        a,b=(u-x)/length,(v-y)/length
        strip=Image.new('L',(round(length)+2*pad,2*pad))
        pen=ImageDraw.Draw(strip)
        pen.polygon([(pad+a*(p-x)+b*(q-y),pad-b*(p-x)+a*(q-y)) for p,q in points],255)
        radius=dot[2]-x
        pen.ellipse((pad-radius,pad-radius,pad+radius,pad+radius),255)
        if hint.grade=='premove':
            step=max(8,round(size*.025))
            for start in range(pad+step,round(length)+pad-2*step,step):
                pen.rectangle((start,0,start+step//3,2*pad),0)
        glow=strip.filter(ImageFilter.GaussianBlur(max(1,size*.005))).point(lambda t:t*STYLE['glows'][k]/100)
        glow.paste(255,mask=strip)
        angle=-math.degrees(math.atan2(b,a))
        alpha=glow.rotate(angle,Image.Resampling.BILINEAR,expand=True)
        px,py=round((x+u-alpha.width)/2+sx),round((y+v-alpha.height)/2+sy)
        solid=Image.new('RGBa',alpha.size,color(tint,hint.opacity))
        im.paste(solid,(px,py),alpha)
    return im


@lru_cache(maxsize=60)
def icon(key,size):
    root=Path(__file__).resolve().parent
    for folder in (root/'rating-chess-moves',root.parent/'rating-chess-moves'):
        try:
            with Image.open(folder/(key+'.png')) as src:
                return src.convert('RGBA').resize((size,size),Image.Resampling.LANCZOS)
        except OSError:
            continue


@lru_cache(maxsize=24)
def font(size):
    return ImageFont.truetype('segoeuib.ttf',size)


def badges(hints):
    main=hints[0]
    ev=main.evaluation
    labels=[]
    if ev and ev.mate and abs(ev.mate)<=5:
        n=abs(ev.mate)
        suffix='ход' if n==1 else ('хода' if n<5 else 'ходов')
        labels.append((f'Мат в {n} {suffix}', '#ffffff' if ev.mate>0 else '#9acfff'))
    if main.move.promotion:
        labels.append(('= '+chess.piece_symbol(main.move.promotion).upper(),'#70efbd'))
    if main.live:
        d=main.live
        if d.alert:
            labels.append(('Угроза мата в 1','#ff8884'))
        if d.coverage:
            labels.append(((d.risk or 'Допустим')+' · '+d.coverage,'#ffb169' if d.risk else '#7af0bb'))
        if d.recapture:
            labels.append(('Ответное взятие '+d.recapture.uci(),'#77e4ff'))
        if d.unique:
            labels.append(('Критический ход','#ffda66'))
    if main.reply:
        labels.append(('Если '+main.reply.san,'#d7adff'))
    return labels


def bar_image(area,white,black,bounds):
    x,y,s=area
    bar=max(9,round(s*.021))
    gap=max(2,round(s*.006))
    left,_,width,_=bounds
    bx=x-bar-gap
    if bx<left and x+s+gap+bar<=left+width:
        bx=x+s+gap
    split=round(s*(white if black else 1-white))
    result=Image.new('RGBa',(bar,s),color('#fafafa' if black else '#272934',.97))
    if split<s:
        result.paste(color('#272934' if black else '#fafafa',.97),(0,split,bar,s))
    return (bx,y,s),result


class EvalBar(Layer):
    def __init__(self,master):
        super().__init__(user.GetAncestor(master.winfo_id(),2))
        self.last=None

    def show(self,area,white,black):
        key=area,white,black
        if self.last!=key:
            self.update(*bar_image(area,white,black,desktop()))
            self.last=key
        self.present()


def sequence(main):
    if main.live and main.live.sequence:
        return list(main.live.sequence)
    return [main.reply] if main.reply else []


def indicators(result,main,black,mask=False):
    if not main.live:
        return
    size=result.width
    draw=ImageDraw.Draw(result)
    for sq in main.live.danger:
        x,y=center(sq,black,size)
        r=size*.058
        draw.rounded_rectangle((x-r,y-r,x+r,y+r),radius=r*.15,
            outline=255 if mask else color('#ff5559',.85),width=max(2,int(size*.004)))
    if main.live.ghost:
        x,y=center(main.move.to_square,black,size)
        r=size*.046
        if mask:
            draw.rectangle((x-r,y-r,x+r,y+r),255)
        else:
            d=round(2*r)
            icon_img=Image.new('RGBA',(d,d))
            ImageDraw.Draw(icon_img).text((r,r),main.live.ghost,anchor='mm',
                font=ImageFont.truetype('seguisym.ttf',round(r*1.7)),fill='#ffffffa0',stroke_width=1,stroke_fill='#191b28bb')
            sprite=icon_img.convert('RGBa')
            result.paste(sprite,(round(x-r),round(y-r)),sprite)
    seq=sequence(main)
    if len(seq)>1:
        for i,h in enumerate(seq,1):
            x,y=center(h.move.to_square,black,size)
            x+=size*.034
            y-=size*.033
            r=max(6,size*.014)
            draw.ellipse((x-r,y-r,x+r,y+r),255 if mask else color('#803ada',.96))
            if not mask:
                draw.text((x,y),str(i),font=font(round(r*1.2)),anchor='mm',fill=(255,255,255,255))


def decorate(area,hints,black):
    s=area[2]
    main=hints[0]
    ev=main.evaluation
    margin=max(4,round(s*.007))
    result=paint(s,hints+sequence(main),black)
    indicators(result,main,black)
    draw=ImageDraw.Draw(result)
    key=(ev.played if ev else '') or main.grade
    d=max(16,round(s*.035))
    if key:
        symbol=icon(key,d)
        if symbol:
            pos=(margin,margin,margin+d,margin+d)
            draw.ellipse(pos,color('#171b24',.86))
            symbol=symbol.convert('RGBa')
            result.paste(symbol,pos[:2],symbol)
    ty=margin
    face=font(max(10,round(s*.015)))
    for text,shade in badges(hints):
        w=round(face.getlength(text))+margin*2
        h=face.size+margin*2
        tag=Image.new('RGBA',(w,h))
        pen=ImageDraw.Draw(tag)
        pen.rounded_rectangle((0,0,w-1,h-1),radius=h//2,fill='#101920f2')
        pen.text((w/2,h/2-1),text,font=face,anchor='mm',fill=shade)
        tag=tag.convert('RGBa')
        result.paste(tag,(s-margin-w,ty),tag)
        ty+=h+3
    return area,result


class Arrows(Layer):
    def __init__(self,master):
        super().__init__(user.GetAncestor(master.winfo_id(),2))
        self.last=None

    def show(self,area,hints,black):
        key=area,tuple(hints),black
        if key!=self.last:
            self.update(*decorate(area,hints,black))
            self.last=key
        self.present()


class Select(tk.Toplevel):
    def __init__(self, parent, finished,clock=False):
        super().__init__(parent)
        self.clock=clock
        self.withdraw()
        self.finished = finished
        self.overrideredirect(True)
        self.attributes('-topmost', True, '-alpha', .43)
        self.canvas = tk.Canvas(self,bg='#08101b',cursor='crosshair',highlightthickness=0)
        self.canvas.pack(fill='both',expand=True)
        self.x, self.y, width, height = desktop()
        title='Выделите цифры своих часов' if clock else 'Выделите доску от угла до угла'
        self.canvas.create_text(width//2, 55, text=title+'   •   Esc для отмены',
                                font=('Segoe UI',18,'bold'),fill='white')
        place(self,self.x,self.y,width,height)
        self.deiconify()
        self.focus_force()
        self.bind('<Escape>',lambda e:self.done(None))
        self.bind('<Button-1>', self.press)
        self.bind('<B1-Motion>',self.drag)
        self.bind('<ButtonRelease-1>',self.release)
        self.start = None

    def press(self,e):
        self.start = e.x,e.y

    def drag(self,e):
        if self.start is None:
            return
        x,y = self.start
        if self.clock:
            x1,x2=sorted((x,e.x))
            y1,y2=sorted((y,e.y))
            self.canvas.delete('box')
            self.canvas.create_rectangle(x1,y1,x2,y2,outline=COLORS[0],width=2,tags='box')
            return x1+self.x,y1+self.y,x2+self.x,y2+self.y
        s = min(abs(e.x-x),abs(e.y-y))
        x,y = x if e.x>x else x-s, y if e.y>y else y-s
        self.canvas.delete('box')
        self.canvas.create_rectangle(x,y,x+s,y+s,outline=COLORS[0],width=4,tags='box')
        for i in range(1,8):
            k = i*s/8
            self.canvas.create_line(x+k,y,x+k,y+s,fill='white',tags='box')
            self.canvas.create_line(x,y+k,x+s,y+k,fill='white',tags='box')
        return (x+self.x,y+self.y,s)

    def release(self,e):
        area = self.drag(e)
        if area and self.clock:
            if 20<=area[2]-area[0]<=600 and 10<=area[3]-area[1]<=180:
                self.done(area)
        elif area and area[2] >= 240:
            self.done(area)

    def done(self,area):
        self.destroy()
        self.finished(area)


def listen(send):
    # Only explicitly registered Windows shortcuts, no keyboard hook.
    msg = wintypes.MSG()
    for i in (7,8,9):
        if not user.RegisterHotKey(None,i,0x4000,0x70+i-1):
            send(('unavailable',i))
    while user.GetMessageW(ctypes.byref(msg),None,0,0)>0:
        if msg.message == 0x0312:
            send(('key',int(msg.wParam)))
