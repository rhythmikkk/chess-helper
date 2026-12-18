"""Compare piece contours without including hover colour or the helper's arrows."""
import numpy as np
from PIL import Image,ImageFilter,ImageDraw
from overlay import paint,badges,font,indicators
from vision import highlights, site_for, LICHESS, palette_of, tiles

SIDE=256


def theme_sample(image):
    # One point near each tile corner, away from the piece and labels.
    # A median across 32 squares ignores moves, arrows and hover effects.
    return palette_of(tiles(image,4)[:,:,0,0])


def signature(image,lichess=False,cutoffs=(80,215)):
    small=image.resize((SIDE,SIDE),Image.Resampling.NEAREST)
    if lichess:
        # Lichess adds legal destination dots when a piece is selected.
        # Keep only solid black / white piece ink, so dots and check glows
        # cannot trigger a rescan of a stationary position.
        r,g,b=np.moveaxis(np.asarray(small.convert('RGB')),-1,0)
        ink=np.zeros((SIDE,SIDE),np.int16)
        ink[np.maximum(r,g)<cutoffs[0]]=-64
        ink[np.minimum(g,b)>cutoffs[1]]=64
        return ink.reshape(8,32,8,32).transpose(0,2,1,3)[:,:,3:29,3:29]
    cells=np.asarray(small.convert('L'),dtype=np.int16).reshape(8,32,8,32).transpose(0,2,1,3)
    # Ignore the grid; shifts in the brightness of a whole cell are harmless.
    dx=abs(cells[:,:,3:29,4:30]-cells[:,:,3:29,2:28])
    dy=abs(cells[:,:,4:30,3:29]-cells[:,:,2:28,3:29])
    return np.minimum(np.maximum(dx,dy),65)


def ink(hints,black,size=984):
    if not hints:
        return None
    mask=paint(SIDE,hints,black,mask=True).filter(ImageFilter.MaxFilter(5))
    indicators(mask,hints[0],black,True)
    draw=ImageDraw.Draw(mask)
    scale=SIDE/size
    margin=max(4,round(size*.007))
    if hints[0].grade:
        edge=round((margin+max(16,round(size*.035)))*scale)+3
        draw.rectangle((0,0,edge,edge),255)
    labels=badges(hints)
    if labels:
        face=font(max(10,round(size*.015)))
        y=margin
        for label,_ in labels:
            w=face.getlength(label)+3*margin
            y+=face.size+2*margin+3
            draw.rectangle((SIDE-round(w*scale)-3,0,SIDE,round(y*scale)+2),255)
    return np.asarray(mask,dtype=bool).reshape(8,32,8,32).transpose(0,2,1,3)[:,:,3:29,3:29]


def differences(old,new,mask=None):
    delta=abs(old-new)>19
    if mask is not None:
        delta[mask]=False
    return np.count_nonzero(delta,axis=(2,3))


class Monitor:
    def __init__(self):
        self.reset()

    def reset(self,image=None):
        self.size=image.width if image is not None else 984
        self.palette=theme_sample(image) if image is not None else None
        self.theme_changed=False
        self.lichess=image is not None and site_for(image)==LICHESS
        self.cutoffs=(80,215)
        if self.lichess:
            low=self.palette[:,:2].max(1).min()
            high=self.palette[:,1:].min(1).max()
            self.cutoffs=(min(80,low*.58),max(215,high+.45*(255-high)))
        self.ref=signature(image,self.lichess,self.cutoffs) if image is not None else None
        self.marks=highlights(image) if image is not None else ()
        self.pending_marks=()
        self.single=None
        self.single_count=0
        self.mask=None
        self.previous=None

    def arrows(self,hints,black):
        self.mask=ink(hints,black,self.size)
        self.previous=None

    def moved(self,image,fast=False):
        if self.ref is None:
            return False
        changed=abs(theme_sample(image)-self.palette).max()>14
        confirmed_theme=changed and self.theme_changed
        self.theme_changed=changed
        if confirmed_theme:
            return True
        # A site's last-move paint can arrive after its piece animation. Only
        # rescan for a new complete pair, stable over two frames. Losing the
        # paint when a piece is selected should not trigger a screen refresh.
        pair=highlights(image)
        changed_pair=bool(pair and pair!=self.marks and pair==self.pending_marks)
        self.pending_marks=pair
        difference=differences(self.ref,signature(image,self.lichess,self.cutoffs),self.mask)
        # An arrow or ghost can mask almost the entire second square.
        # Confirm a large isolated change on three frames before a clean read.
        cells=difference>=25
        single=int(difference.argmax()) if difference.max()>=70 and np.count_nonzero(cells)==1 else None
        self.single_count=(self.single_count+1 if single==self.single else 1) if single is not None else 0
        self.single=single
        confirmed=((fast and np.count_nonzero(difference>=82)>=2) or
                   (self.previous is not None and np.count_nonzero(self.previous & cells)>=2))
        self.previous=cells if np.count_nonzero(cells)>=2 else None
        return confirmed or changed_pair or self.single_count==3
