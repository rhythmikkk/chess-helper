"""Local digital clock reader. No desktop images are retained."""
from functools import lru_cache
import numpy as np
from PIL import Image,ImageFont,ImageDraw,ImageGrab


def runs(bits):
    edges=np.flatnonzero(np.diff(np.r_[False,bits,False]))
    return list(zip(edges[::2],edges[1::2]))


def shape(a):
    rows,cols=np.nonzero(a)
    patch=a[rows.min():rows.max()+1,cols.min():cols.max()+1]
    img=Image.fromarray(patch.astype('uint8')*255).resize((14,22),Image.Resampling.BILINEAR)
    return np.asarray(img,dtype=np.float32).ravel()/255


@lru_cache(maxsize=1)
def samples():
    bank=[]
    for family in ['segoeuib.ttf','arialbd.ttf','arial.ttf','consolab.ttf','segoeui.ttf']:
        for size in (18,29,44):
            try:
                face=ImageFont.truetype(family,size)
            except OSError:
                continue
            for n in range(10):
                frame=Image.new('L',(60,60))
                ImageDraw.Draw(frame).text((2,0),str(n),font=face,fill=255)
                bank.append(shape(np.asarray(frame)>120))
    return np.asarray(bank)


def read_clock(image):
    a=np.asarray(image.convert('L'))
    for binary in (a>168,a<87):
        for top,bottom in runs(binary.any(1)):
            height=bottom-top
            if height<10 or height>90:
                continue
            line=binary[top:bottom]
            chars=[]
            for x,end in runs(line.any(0)):
                piece=line[:,x:end]
                spans=runs(piece.any(1))
                if len(spans)==2 and end-x<height*.36:
                    chars.append(':')
                elif end-x>height or spans[-1][1]-spans[0][0]<height*.69:
                    chars.append('.')
                else:
                    diff=np.abs(samples()-shape(piece)).mean(1)
                    chars.append(str(diff.argmin()%10) if diff.min()<.215 else '?')
            import re
            match=re.search(r'(?<!\d)(\d{1,2}):([0-5]\d)(?!\d)', ''.join(chars))
            if match:
                return int(match[1])*60+int(match[2])


def detect(area,box=None):
    x,y,s=area
    # Lower clock next to the board or in the player's strip underneath.
    zones=([box] if box else [(x+int(.74*s),y+s+2,x+s,y+s+int(.11*s)),
        (x+s+10,y+int(.54*s),x+s+int(.26*s),y+int(.85*s))])
    for rect in zones:
        try:
            frame=ImageGrab.grab(bbox=rect,all_screens=True,include_layered_windows=False)
            t=read_clock(frame)
            if t is not None:
                return t
        except (OSError,ValueError):
            pass
