"""Screen recognition for the supplied Chess.com and Lichess boards."""
from pathlib import Path
import numpy as np
from PIL import Image, ImageChops, ImageFilter
import chess

HERE = Path(__file__).resolve().parent
SAMPLE = 'N1bk2nr/pp1p1ppp/8/2b2q2/2Pn4/1P2P1p1/PB1P2BP/R2QK1NR b K - 0 1'
SIZE = 48
LICHESS = 'Lichess'
CHESS_COM = 'Chess.com'


PARITY=np.indices((8,8)).sum(0)%2
DEFAULTS={LICHESS:np.array([[240,217,181],[181,136,99]]),
          CHESS_COM:np.array([[100,112,130],[40,46,59]])}


def tiles(image,n):
    frame=image.resize((8*n,8*n),Image.Resampling.NEAREST).convert('RGB')
    return np.asarray(frame,dtype=np.int16).reshape(8,n,8,n,3).transpose(0,2,1,3,4)


def palette_of(backgrounds):
    return np.stack([np.median(backgrounds[PARITY==p],axis=0) for p in (0,1)]).astype(np.int16)


def site_for(image):
    # Rank labels occupy opposite corners. Sample the inner six ranks to
    # exclude board handles, round corners and overlaid status badges.
    c=tiles(image,32)
    def labelled(p):
        delta=abs(p-np.median(p,axis=(1,2),keepdims=True))
        return np.count_nonzero((delta.max(-1)>20).sum((1,2))>=2)
    left=labelled(c[1:7,0,3:8,1:6])
    right=labelled(c[1:7,7,1:6,-4:-1])
    if max(left,right)>=4 and abs(left-right)>=2:
        return LICHESS if right>left else CHESS_COM
    # Pure black interiors are characteristic of the Cburnett set.
    core=c[:,:,9:23,9:23]
    return LICHESS if np.count_nonzero(core.max(-1)<15)>40 else CHESS_COM


def calibration(image):
    c=tiles(image,16)
    margins=np.concatenate((c[:,:,1,2:14],c[:,:,14,2:14],c[:,:,2:14,1],c[:,:,2:14,14]),axis=2)
    bg=np.median(margins,axis=2).astype(np.int16)
    return bg,palette_of(bg)


def square(row, col, black):
    return chess.square(7-col if black else col, row if black else 7-row)


def highlights(image, side=8):
    """Find a complete last-move pair on either supported board."""
    n=side*16
    rgb=np.asarray(image.resize((n,n),Image.Resampling.NEAREST).convert('RGB'),
                   dtype=np.int16).reshape(side,16,side,16,3).transpose(0,2,1,3,4)
    # Sample the four inner margins. A piece can cover the centre, and an
    # arrow crossing a square usually only touches one or two of the edges.
    margins=np.stack((rgb[:,:,1,2:14],rgb[:,:,14,2:14],
                      rgb[:,:,2:14,1],rgb[:,:,2:14,14]))
    if side==8:
        # Match a pair of solid, atypical tile fills independently of hue.
        bg=np.median(margins,axis=(0,3)).astype(np.int16)
        base=palette_of(bg)[PARITY]
        distance=np.abs(bg-base).max(-1)
        noise=np.median(distance)
        strong=distance>max(16,noise*3+5)
        if strong.sum()>2:
            # A checked king has its own red glow in addition to the pair.
            shift=bg-base
            strong&=(shift[:,:,0]-shift[:,:,1]<48)
        if strong.sum()==2:
            similar=(np.abs(margins-bg[None,:,:,None,:]).max(-1)<24).sum(-1)
            if np.all((similar[:,strong]>=5).sum(0)>=3):
                return tuple(map(int,np.flatnonzero(strong)))
    r,g,b=np.moveaxis(margins,-1,0)
    blue=(g-r>=21)&(g-r<=45)&(b-g>=15)&(b-g<=34)&(2*g-r-b>=1)
    # The yellow-green last move on the Lichess brown board differs from
    # the darker green selected square, destination dots and red check.
    yellow=(g-b>=73)&(r-g>=-16)&(r-g<=21)&(r>=146)&(g>=143)
    marked=((blue|yellow).sum(axis=-1)>=5).sum(axis=0)>=3
    indices=np.flatnonzero(marked)
    return tuple(map(int,indices)) if len(indices)==2 else ()


def last_move(board,black,marks):
    """Confirm an empty source, an occupied destination and plausible geometry."""
    if len(marks)!=2:
        return None
    origin,dest=(square(*divmod(i,8),black) for i in marks)
    if board.piece_at(origin):
        origin,dest=dest,origin
    piece=board.piece_at(dest)
    if not piece or board.piece_at(origin):
        return None

    forward=1 if piece.color else -1
    step=(chess.square_rank(dest)-chess.square_rank(origin))*forward
    files=abs(chess.square_file(dest)-chess.square_file(origin))
    home=0 if piece.color else 7
    if piece.piece_type==chess.PAWN:
        double=(step==2 and files==0 and chess.square_rank(origin)==home+forward
                and not board.piece_at((origin+dest)//2))
        if not (double or (step==1 and files<=1)):
            return None
    elif piece.piece_type==chess.KING and files==2:
        # Standard castling moves both the king and a rook.
        if origin!=chess.square(4,home) or step!=0:
            return None
        rook=chess.square(5 if dest>origin else 3,home)
        if board.piece_at(rook)!=chess.Piece(chess.ROOK,piece.color):
            return None
    elif not board.attacks_mask(dest) & chess.BB_SQUARES[origin]:
        # The piece seen on the last rank may have just been promoted.
        if (piece.piece_type!=chess.KING and step==1 and files<=1
                and chess.square_rank(dest)==7-home):
            return chess.Move(origin,dest,promotion=piece.piece_type)
        return None
    return chess.Move(origin,dest)


def overlay_mask(image):
    """Exclude coloured arrow strokes from piece templates, including their outline."""
    def strokes(n):
        img=image.resize((n,n),Image.Resampling.NEAREST).convert('RGB')
        r,g,b=np.moveaxis(np.asarray(img,dtype=np.int16),-1,0)
        gr,bg=g-r,b-g
        return (gr>44)|((gr>=18)&(gr-bg>=15))|((bg>=17)&(gr<2)&(b-r>=7))
    if np.count_nonzero(strokes(128))<5:
        return None
    mask=strokes(8*SIZE)
    # Dilate without modifying the input image. Ignore three pixels around
    # the coloured ink in both directions to account for antialiasing.
    padded=np.pad(mask,((3,3),(0,0)))
    rows=np.logical_or.reduce([padded[i:i+8*SIZE,:] for i in range(7)])
    padded=np.pad(rows,((0,0),(3,3)))
    mask=np.logical_or.reduce([padded[:,i:i+8*SIZE] for i in range(7)])
    return mask.reshape(8,SIZE,8,SIZE).transpose(0,2,1,3).reshape(64,SIZE,SIZE)


def features(image):
    gray = image.convert('L').resize((8*SIZE, 8*SIZE), Image.Resampling.LANCZOS)
    px = np.asarray(gray.filter(ImageFilter.GaussianBlur(.55)), dtype=np.float32)
    cells = px.reshape(8, SIZE, 8, SIZE).transpose(0, 2, 1, 3).reshape(64, SIZE, SIZE)
    # Ignore coordinates and cell borders. Compare local edges so that both
    # square colours and last-move highlights can share one template.
    coords = cells[::8, 4:15, 2:9].copy()
    coords -= coords[:, :1, :].mean((1,2), keepdims=True)
    coords = np.abs(coords).clip(max=75)
    coords /= np.sqrt((coords**2).sum((1,2),keepdims=True)) + .01
    dx = cells[:, 3:-3, 4:-2] - cells[:, 3:-3, 2:-4]
    dy = cells[:, 4:-2, 3:-3] - cells[:, 2:-4, 3:-3]
    edges = np.hypot(dx, dy)
    edges[:, :12, :6] = 0
    edges[:, -12:, -7:] = 0
    edges = (edges-6).clip(0, 52)
    edges = (edges + np.roll(edges, 1, 1) + np.roll(edges, -1, 1)
             + np.roll(edges, 1, 2) + np.roll(edges, -1, 2)) / 5
    return cells, coords, edges


def lichess_coords(image,adaptive=False):
    """Align the two strips of labels by their printed size, independent of zoom."""
    side=image.width
    strip=round(side*.28/8)
    def digits(crop,vertical):
        size=(27,768) if vertical else (768,27)
        p=np.asarray(crop.convert('RGB').resize(size,Image.Resampling.BILINEAR),np.float32)
        if vertical:
            p=p.reshape(8,96,27,3)[:,2:29,6:26]
        else:
            p=p.reshape(27,8,96,3).transpose(1,0,2,3)[:,:26,1:21]
        # Filter out neutral piece ink and ignore the direction of contrast.
        # Rank/file text alternates between tan and brown after a board flip.
        r,g,b=np.moveaxis(p,-1,0)
        ink=np.abs(g-np.median(g,axis=(1,2),keepdims=True))
        if adaptive:
            delta=np.abs(p-np.median(p,axis=(1,2),keepdims=True)).max(-1)
            ink=(delta-10).clip(0,68)
            # Ignore the inner edge of the strip where piece outlines can intrude.
            if vertical:
                ink[:,21:]=0
                ink[:,:,:4]=0
            else:
                ink[:,:5]=0
                ink[:,:,15:]=0
        else:
            ink=np.where(r-b>38,(ink-11).clip(0,68),0)
        # Shared crop for all eight glyphs keeps the distinct widths, baselines
        # and descenders. The extreme corners can have a rounded border.
        density=ink[1:7].mean(0)
        ys,xs=np.where(density>10)
        if len(ys)<10:
            return np.zeros((8,16,12),np.float32)
        y0,y1=ys.min(),ys.max()+1
        x0,x1=xs.min(),xs.max()+1
        data=ink[:,y0:y1,x0:x1].reshape(8*(y1-y0),x1-x0)
        vals=np.asarray(Image.fromarray(data).resize((12,8*16),Image.Resampling.BILINEAR)).reshape(8,16,12)
        return vals/(np.linalg.norm(vals,axis=(1,2),keepdims=True)+12)
    ranks=digits(image.crop((side-strip,0,side,side)),True)
    files=digits(image.crop((0,side-strip,side,side)),False)
    return np.stack((ranks,files))


DARK_INK=[round(255*min(1,max(0,(110-x)/95))) for x in range(256)]
LIGHT_INK=[round(255*min(1,max(0,(x-202)/48))) for x in range(256)]


def lichess_features(image,training=False):
    """Two ink channels keep black and white silhouettes distinct on both tiles."""
    n=8*SIZE
    method=Image.Resampling.BILINEAR if training else Image.Resampling.NEAREST
    im=image.resize((n,n),method)
    r,g,b=im.split()[:3] if im.mode in ('RGB','RGBA') else im.convert('RGB').split()
    dark=ImageChops.lighter(r,g).point(DARK_INK)
    light=ImageChops.darker(g,b).point(LIGHT_INK)
    ink=np.asarray(Image.merge('LA',(dark,light)))
    cells=ink.reshape(8,SIZE,8,SIZE,2).transpose(0,2,1,3,4).reshape(64,SIZE,SIZE,2)
    cells=cells[:,3:-3,3:-3].astype(np.float32)/255
    cells[:,:6,-4:]=0
    cells[:,-6:,:4]=0
    cells[:,-5:,-5:]=0  # board resize handle
    return cells


def train(image, target=HERE/'pieces.npz', additional=None, lichess=None):
    cells, coords, edges = features(image)
    board = chess.Board(SAMPLE)
    names, vectors = [], []
    for i, e in enumerate(edges):
        piece = board.piece_at(square(*divmod(i, 8), True))
        if piece:
            names.append(piece.symbol())
            vectors.append(e)
    if additional is not None:
        # Complement the original templates with the same pieces on
        # opposite-coloured squares from the user's second position.
        _,_,extra=features(additional)
        for sq,name in [('a8','r'),('d8','q'),('g8','k')]:
            i=chess.parse_square(sq)^7
            names.append(name)
            vectors.append(extra[i])
    data=dict(names=names,vectors=vectors,coords=coords)
    if lichess is not None:
        start=chess.Board()
        ink=lichess_features(lichess,training=True)
        symbols,templates=[],[]
        for i,cell in enumerate(ink):
            piece=start.piece_at(square(*divmod(i,8),False))
            if piece and piece.symbol() not in symbols:
                symbols.append(piece.symbol())
                templates.append(cell)
        data.update(lich_names=symbols,lich_vectors=templates,lich_coords=lichess_coords(lichess))
    np.savez_compressed(target, **data)


def correlate(samples,templates,mask=None,allow_offset=False):
    """Cosine similarity allowing small errors at manually selected boundaries."""
    flat=samples.reshape(len(samples),-1)
    energy=np.linalg.norm(flat,axis=1)
    matches=np.zeros((len(samples),len(templates)),np.float32)
    occupied=np.flatnonzero(energy>=4)
    if not len(occupied):
        return energy,matches
    src=samples[occupied]
    if mask is not None:
        # If several arrows originate on the same piece much of the
        # template itself is hidden. Normalise both vectors over visible ink.
        covered=mask[occupied].astype(np.float32)
        weight=(templates**2).reshape(len(templates),-1,samples.shape[-1]).sum(2)
    best=np.zeros((len(src),len(templates)),np.float32)
    shifts=[(0,0),(-1,0),(1,0),(0,-1),(0,1),(-1,-1),(-1,1),(1,-1),(1,1)]
    if allow_offset:
        shifts.extend((x,y) for x in range(-2,3) for y in range(-2,3) if max(abs(x),abs(y))==2)
    for dx,dy in shifts:
        shifted=np.roll(src,(dx,dy),(1,2)) if dx or dy else src
        scores=shifted.reshape(len(src),-1)@templates.T
        if mask is not None:
            mask_shift=np.roll(covered,(dx,dy),(1,2)).reshape(len(src),-1)
            scores/=np.sqrt(np.maximum(1-mask_shift@weight.T,.10))
        np.maximum(best,scores,out=best)
        if dx==dy==0 and np.all(best.max(1)>.95*energy[occupied]):
            break
        if dx==dy==1 and np.all(best.max(1)>.80*energy[occupied]):
            break
    matches[occupied]=best/energy[occupied,None]
    return energy,matches


class Vision:
    def __init__(self):
        with np.load(HERE/'pieces.npz') as data:
            self.names = data['names']
            self.coords = data['coords']
            v = data['vectors']
            self.templates = (v / np.linalg.norm(v, axis=(1,2), keepdims=True)).reshape(len(v), -1)
            self.lich_names=data.get('lich_names')
            if self.lich_names is not None:
                self.lich_coords=data['lich_coords']
                shapes=data['lich_vectors'].reshape(len(self.lich_names),-1)
                self.lich_templates=shapes/np.linalg.norm(shapes,axis=1,keepdims=True)

    def read_lichess(self,image,black,bg=None):
        if self.lich_names is None:
            raise ValueError('Не найдены шаблоны Lichess. Проверьте pieces.npz.')
        if bg is None:
            cells=lichess_features(image)
            mask=overlay_mask(image)
        else:
            # Adjust both ink thresholds to the actual fill of each square.
            px=tiles(image,SIZE)
            low=np.minimum(115,bg.max(-1)*.76)[:,:,None,None]
            high=np.maximum(160,bg.min(-1)+.32*(255-bg.min(-1)))[:,:,None,None]
            dark=(low-px.max(-1))/np.maximum(1,low*.85)
            light=(px.min(-1)-high)/np.maximum(1,(255-high)*.9)
            cells=np.stack((dark,light),-1).clip(0,1).astype(np.float32)
            cells=cells.reshape(64,SIZE,SIZE,2)[:,3:-3,3:-3].copy()
            cells[:,:7,-5:]=cells[:,-7:,:5]=cells[:,-5:,-5:]=0
            mask=None
        if mask is not None:
            mask=mask[:,3:-3,3:-3]
            cells[mask]=0
        energy,matches=correlate(cells,self.lich_templates,mask,allow_offset=image.width<640)
        names=self.lich_names[matches.argmax(1)]
        if black is None and np.count_nonzero(energy>=4)==32:
            # At the start the pieces identify the orientation even if the
            # browser has hidden the labels or the selected area clips them.
            symbols=''.join(name if e>=4 else '.' for name,e in zip(names,energy))
            initial='rnbqkbnrpppppppp'+'.'*32+'PPPPPPPPRNBQKBNR'
            if symbols in (initial,initial[::-1]):
                black=symbols==initial[::-1]
        if black is None:
            coords=lichess_coords(image,bg is not None)
            # Compare both orders with a small allowance for browser scaling.
            def agreement(reference):
                scores=[(np.roll(coords,(i,j),(2,3))*reference).sum((1,2,3))
                        for i in (-1,0,1) for j in (-1,0,1)]
                return float(np.max(scores,axis=0).sum())
            direction=agreement(self.lich_coords)-agreement(self.lich_coords[:,::-1])
            if abs(direction)<.20:
                raise ValueError('Не вижу координаты Lichess. Укажите цвет снизу.')
            black=direction<0
        board=chess.Board(None)
        for i,name in enumerate(names):
            if energy[i]<4:
                continue
            sq=square(*divmod(i,8),black)
            if matches[i].max()<.66:
                raise ValueError('Неясно поле '+chess.square_name(sq)+'. Проверьте тему и границы.')
            board.set_piece_at(sq,chess.Piece.from_symbol(name))
        return board,black

    def read(self, image, black=None):
        site=site_for(image)
        bg,palette=calibration(image)
        adaptive=abs(palette-DEFAULTS[site]).max()>18
        reader=self.read_lichess if site==LICHESS else self.read_chess_com
        board,black=reader(image,black,bg if adaptive else None)
        if any(len(board.pieces(chess.KING, c)) != 1 for c in chess.COLORS):
            raise ValueError('Не вижу двух королей. Проверьте область доски.')
        return board,black

    def read_chess_com(self,image,black,bg=None):
        if bg is None:
            cells,coords,edges=features(image)
            mask=overlay_mask(image)
        else:
            # Keep the original label contrast and map only the local
            # background to the grey range used to train the piece templates.
            px=tiles(image,SIZE)
            delta=np.abs(px-bg[:,:,None,None,:]).max(-1)
            field=np.where(PARITY,51,117)[:,:,None,None]
            weight=((delta-9)/20).clip(0,1)
            gray=px.mean(-1)
            mapped=(gray*weight+field*(1-weight)).astype(np.uint8)
            mapped[:,0,:16,:10]=field[:,0]
            mapped[7,:,-13:,-10:]=field[7,:]
            frame=Image.fromarray(mapped.transpose(0,2,1,3).reshape(SIZE*8,SIZE*8))
            cells,_,edges=features(frame)
            coords=gray[:,0,4:15,2:9].copy()
            coords-=coords[:,:1,:].mean((1,2),keepdims=True)
            coords=np.abs(coords).clip(max=75)
            coords/=np.linalg.norm(coords,axis=(1,2),keepdims=True)+.01
            mask=None
        if mask is not None:
            edges[mask[:,3:-3,3:-3]]=0
            cells[mask]=0
        # Compare printed ranks in the left margin, independent of piece colour.
        direction = float(((self.coords-self.coords[::-1])*coords).sum())
        if black is None:
            if abs(direction) < .17:
                raise ValueError('Не вижу цифры. Укажите цвет снизу.')
            black = direction > 0
        board = chess.Board(None)
        uncertain = []
        energy,matches=correlate(edges,self.templates)
        for i, row in enumerate(matches):
            if energy[i] < 100:
                continue
            sq = square(*divmod(i, 8), black)
            # Colour by bright interior. Dark piece outlines can have greater
            # contrast than the fill on light squares.
            white = int(np.count_nonzero(cells[i, 12:39, 12:36] > 193)) > 55
            if bg is not None and bg[divmod(i,8)].min()>211:
                # On a near-white tile the normalised fill may disappear.
                # The narrow centre strip lies inside even a pawn or bishop.
                interior=gray[divmod(i,8)][20:36,20:28]
                white=bool(np.median(interior)>176)
            eligible = np.array([s.isupper() == white for s in self.names])
            j = int((row*eligible).argmax())
            if row[j] < .53:
                uncertain.append(chess.square_name(sq))
                continue
            board.set_piece_at(sq, chess.Piece.from_symbol(self.names[j]))
        if uncertain:
            raise ValueError('Неясны поля ' + ', '.join(uncertain[:4]) + '. Выделите доску точнее.')
        return board, black


def axis_candidates(img):
    # Find evenly spaced peaks in the contrast between neighbouring rows.
    d = abs(img[2:] - img[:-2]).clip(0, 80).mean(1)
    d = np.convolve(d, [1,2,1], 'same')
    peaks = np.flatnonzero((d >= np.roll(d, 1)) & (d > np.roll(d, -1)))
    peaks = peaks[np.argsort(-d[peaks])[:90]] + 1
    candidates = []
    for a in peaks:
        # First and last *internal* lines are more reliable than the frame.
        spans = peaks - a
        widths = spans[spans >= 180] / 6
        widths = widths[(a-widths >= -4) & (a+7*widths <= len(img)+4)]
        if not len(widths):
            continue
        idx = np.rint(a + widths[:, None]*np.arange(7)).astype(int) - 1
        scores = np.max(d[idx[:,:,None]+np.arange(-2,3)], 2)
        # A window shifted by an entire file also has seven strong lines.
        # Prefer candidates with two real outer edges as well.
        frame = np.rint(a + widths[:, None]*np.array([-1, 7])).astype(int) - 1
        outer = d[np.clip(frame[:,:,None]+np.arange(-3,4), 0, len(d)-1)].max(2)
        scores = scores.mean(1) + scores.min(1) + outer.min(1)*.7
        for w, score in zip(widths, scores):
            candidates.append((float(score), round(float(a-w)), float(w*8)))
    return sorted(candidates, reverse=True)[:55]


def find_board(image):
    arr = np.asarray(image.convert('L'), dtype=np.float32)
    xs, ys = axis_candidates(arr.T), axis_candidates(arr)
    pairs = []
    for sx, x, w in xs:
        for sy, y, h in ys:
            if abs(w-h) > 5:
                continue
            side = round((w+h)/2)
            x0, y0 = max(0, x), max(0, y)
            side = min(side, image.width-x0, image.height-y0)
            if side < 239:
                continue
            pairs.append((sx*sy, x0, y0, side))
    if not pairs:
        raise ValueError('Доска не найдена. Выделите её вручную.')
    x,y,side=max(pairs)[1:]
    # Flat-colour boards have exact, single pixel steps between cells.
    # Resolve ties from the two-pixel gradient used in the coarse search.
    if site_for(image.crop((x,y,x+side,y+side)))==LICHESS:
        grid=arr[y:y+side,x:x+side]
        def lines(pixels):
            centres=np.rint(np.arange(1,8)*side/8).astype(int)
            samples=centres[:,None]+np.arange(-4,5)
            contrast=np.abs(pixels[samples]-pixels[samples-1]).mean(axis=2)
            edges=samples[np.arange(7),contrast.argmax(1)]
            pitch=float((edges@np.arange(-3,4))/28)
            start=float(edges.mean()-4*pitch)
            if contrast.max(1).min()<18 or np.max(abs(edges-start-pitch*np.arange(1,8)))>1:
                return None
            return round(start),round(8*pitch)
        xs,ys=lines(grid.T),lines(grid)
        if xs and ys and abs(xs[1]-ys[1])<=2:
            x,y=max(0,x+xs[0]),max(0,y+ys[0])
            side=min(round((xs[1]+ys[1])/2),image.width-x,image.height-y)
    return x,y,side


def locate(image, reader, orientation=None, origin=(0,0), previous=None, previous_site=None):
    """Track a nearby grid unless the user has switched to the other site."""
    x,y,s=find_board(image)
    area=(x+origin[0],y+origin[1],s)
    img=image.crop((x,y,x+s,y+s))
    if previous and (not previous_site or site_for(img)==previous_site):
        tolerance=max(100,previous[2]*.23)
        if max(abs(a-b) for a,b in zip(area,previous))>tolerance:
            raise ValueError('Доска переместилась. Нажмите «Найти».')
    board,black=reader.read(img,orientation)
    return area,img,board,black


def transition(previous, target, turn):
    """Reconstruct one move or a move and an immediate reply between frames."""
    side=previous.turn
    missing=previous.occupied_co[side] & ~target.occupied_co[side]
    if not missing or chess.popcount(previous.occupied ^ target.occupied)>8:
        return None
    # A moved piece vacates its source even if the reply captures it.
    # Restrict the reply to its new destination (also covers castling).
    expected=target.piece_map()
    for move in previous.generate_legal_moves(from_mask=missing):
        trial=previous.copy(stack=False)
        trial.push(move)
        reply_dest=target.occupied_co[not side] & ~trial.occupied_co[not side]
        if not reply_dest and turn in (None,trial.turn) and trial.piece_map()==expected:
            return trial
        if reply_dest and turn in (None,side):
            for reply in trial.generate_legal_moves(to_mask=reply_dest):
                trial.push(reply)
                if trial.piece_map()==expected:
                    return trial
                trial.pop()
    return None


def position(board, bottom_black, turn=None, previous=None, last=None):
    """Resolve the side to move independently of the board's orientation."""
    mover=board.piece_at(last.to_square) if last else None
    inferred=not mover.color if mover else None
    if mover and mover.piece_type==chess.PAWN and abs(last.to_square-last.from_square)==16:
        board.ep_square=(last.from_square+last.to_square)//2
    if previous:
        target = board.board_fen()
        if (previous.board_fen()==target and turn in (None,previous.turn)
                and (turn is not None or previous.move_stack or
                     (inferred in (None,previous.turn) and board.ep_square in (None,previous.ep_square)))):
            return previous
        if previous.board_fen()!=target:
            trial=transition(previous,board,turn)
            if trial is not None:
                return trial
            # A sliding piece can briefly look centred on a legal intermediate
            # square. Recheck the final frame from before that apparent move.
            if previous.move_stack:
                parent=previous.copy(stack=1)
                parent.pop()
                trial=transition(parent,board,turn)
                if trial is not None:
                    return trial
    board.turn = turn if turn is not None else (inferred if inferred is not None else not bottom_black)
    if board.ep_square is not None and (board.turn!=inferred or board.status() & chess.STATUS_INVALID_EP_SQUARE):
        board.ep_square=None
    if board.board_fen() == chess.STARTING_BOARD_FEN:
        board.castling_rights = chess.BB_CORNERS
        if turn is None:
            board.turn = chess.WHITE
    if turn is None and not board.is_valid():
        board.ep_square=None
        board.turn = not board.turn
    if not board.is_valid():
        raise ValueError('Недопустимая позиция. Проверьте цвет и очередь хода.')
    return board
