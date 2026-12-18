"""Short-lived analysis and conditional lines for the desktop panel."""
from dataclasses import dataclass,replace
import chess
from review import points,conditional_reply

MODES=('Classic','Hybrid','Human','Aggressive','Safe','Ultra Bullet','Tactical')
DEFAULTS=dict(profile='Classic',turbo=False,predict=True,guard=True,chain=1,
              threats=False,mate=True,critical=True,ghost=False,dynamic=True,
              targets='Стрелки',clock=True,compact=False,latency=True,
              widths=[100]*4,glows=[52]*4,colors=['']*4)
VALUES=(0,1,3,3,5,9,0)


@dataclass(frozen=True)
class Details:
    danger:tuple=()
    alert:bool=False
    unique:bool=False
    recapture:object=None
    risk:str=''
    sequence:tuple=()
    ghost:str=''
    coverage:str=''
    cached:bool=False


def pushed(board,move):
    b=board.copy(stack=False)
    b.push(move)
    return b


def threats(board,own,check_mate):
    b=board.copy(stack=False)
    if b.turn==own:
        if b.is_check():
            return (),False
        b.push(chess.Move.null())
    danger=set()
    mate=False
    for m in b.legal_moves:
        if b.is_capture(m):
            danger.add(m.to_square if not b.is_en_passant(m) else m.to_square^8)
        if check_mate and not mate and b.gives_check(m):
            mate=pushed(b,m).is_checkmate()
    return tuple(sorted(danger)),mate


def loss(board,move):
    after=pushed(board,move)
    value=VALUES[move.promotion or board.piece_type_at(move.from_square)]
    gain=1 if board.is_en_passant(move) else VALUES[board.piece_type_at(move.to_square) or 0]
    if move.promotion:
        gain+=value-1
    worst=0
    for m in after.generate_legal_captures(to_mask=chess.BB_SQUARES[move.to_square]):
        cost=VALUES[after.piece_type_at(m.from_square)]
        retake=any(pushed(after,m).generate_legal_captures(to_mask=chess.BB_SQUARES[move.to_square]))
        worst=max(worst,value-gain-(cost if retake else 0))
    return worst


def choose(board,lines,profile,elo):
    if len(lines)<2 or profile not in ('Aggressive','Safe') or any(h.raw is None for h in lines):
        return lines
    top=points(lines[0].raw,elo)
    if lines[0].raw.is_mate():
        return lines
    def merit(h):
        value=points(h.raw,elo)
        if top-value>.045 or h.raw.is_mate():
            return -1
        if profile=='Safe':
            return value-.08*loss(board,h.move)
        return value+.033*board.gives_check(h.move)+.016*board.is_capture(h.move)
    best=max(lines,key=merit)
    return [best]+[h for h in lines if h!=best]


def reply_risk(board,reply,cancelled=lambda:False):
    """Exhaust every legal opponent move. Counts are not probabilities."""
    total=valid=unsafe=0
    for move in board.legal_moves:
        if cancelled():
            return '', ''
        total+=1
        trial=pushed(board,move)
        if trial.is_game_over() or not trial.is_legal(reply.move):
            continue
        valid+=1
        if loss(trial,reply.move):
            unsafe+=1
    risk='Риск потери материала' if unsafe else 'Условный ответ' if valid<total else ''
    return risk,f'{valid}/{total}'


def extend(engine,trial,reply,n,elo,human,cancelled):
    if not reply:
        return ()
    seq=[reply]
    for _ in range(1,n):
        for move in seq[-1].pv:
            if not trial.is_legal(move):
                return tuple(seq)
            trial.push(move)
        if trial.is_game_over() or cancelled():
            break
        if human:
            m=engine._maia().predict(trial,elo,1)[0][0]
            nxt=pushed(trial,m)
            if nxt.is_game_over() or cancelled():
                break
            answer=engine._maia().predict(nxt,elo,1)[0][0]
        else:
            lines=engine.analyse(trial,'Stockfish',count=1,milliseconds=35,cancelled=cancelled)
            if not lines or len(lines[0].pv)<2:
                break
            m,answer=lines[0].pv[:2]
        extra=conditional_reply(trial.copy(stack=False),reply,m,answer,reply.opacity*100,'')
        if not extra:
            break
        seq.append(extra)
    return tuple(seq)


def cache_key(b,engine,elo,profile,black):
    return b.fen(),engine,elo,profile,black


def play(engine,args,config,cache,send,cancelled):
    board,name,elo,depth,count,ms,black,threshold,alpha=args
    mode=config['profile']
    own=not black
    ours=board.turn==own
    ultra=mode=='Ultra Bullet'
    hybrid=mode=='Hybrid'
    hybrid_min=threshold
    human=name=='Maia3' and not hybrid
    active='Maia3' if human or (hybrid and not ours) else 'Stockfish'
    if ultra:
        count,ms,threshold=1,20,0
    elif config['turbo']:
        ms=35
    if hybrid:
        threshold=0
    if cancelled():
        return
    key=cache_key(board,name,elo,mode,black)
    hit=cache.get(key)
    if hit and ours and board.is_legal(hit.move) and mode not in ('Tactical','Safe'):
        send('preview',[replace(hit,live=Details(cached=True))])
    danger,alert=threats(board,own,config['mate']) if not ultra and (config['threats'] or config['mate']) else ((),False)
    if not config['threats']:
        danger=()
    size=max(count,3) if not ultra and (mode in ('Aggressive','Safe','Tactical') or config['critical'] or not ours) else count

    def prepare(lines):
        if not lines:
            return []
        rows=choose(board,lines,mode if ours else 'Classic',elo)
        main=rows[0]
        unique=board.legal_moves.count()==1
        if len(rows)>1 and main.raw is not None and rows[1].raw is not None and active=='Stockfish':
            unique|=points(main.raw,elo)-points(rows[1].raw,elo)>=.15
        last=board.peek() if board.move_stack else None
        recapture=next((h.move for h in lines if last and board.is_capture(h.move) and
                        h.move.to_square==last.to_square),None) if ours else None
        if recapture:
            prior=board.copy()
            prior.pop()
            if not prior.is_capture(last):
                recapture=None
        tactical=unique or board.is_check() or alert or board.gives_check(main.move) or board.is_capture(main.move) or main.move.promotion or (main.raw is not None and main.raw.is_mate())
        if mode=='Tactical' and not tactical:
            return []
        op=1 if unique else .84 if board.gives_check(main.move) or board.is_capture(main.move) else .74
        glyph=chess.Piece(main.move.promotion or board.piece_type_at(main.move.from_square),board.turn)
        detail=Details(danger,alert,unique and config['critical'],recapture,ghost=glyph.unicode_symbol() if config['ghost'] else '')
        return [replace(main,live=detail,opacity=op if config['dynamic'] else .78)]+rows[1:count]

    def preview(lines):
        rows=prepare(lines)
        if rows and not cancelled():
            if mode=='Safe':
                rows[0]=replace(rows[0],reply=None)
            send('preview',rows)

    lines=engine.combined(board,active,elo,depth,size,ms,black,threshold,alpha,preview,cancelled)
    if cancelled():
        return
    rows=prepare(lines)
    if not rows or ultra:
        send('result',rows)
        return
    main=rows[0]
    trial=pushed(board,main.move) if ours else board.copy(stack=False)
    if trial.is_game_over():
        send('result',rows)
        return
    reply=main.reply
    can_plan=bool(alpha and (threshold or (hybrid and hybrid_min)))
    if not can_plan and (ours or not config['predict']):
        send('result',rows)
        return
    preview(lines)
    options=[]
    if hybrid or (not ours and config['predict']):
        predicted=engine._maia().predict(trial,elo,trial.legal_moves.count())
        options=[m for m,p in predicted]
    if cancelled():
        return
    if hybrid and can_plan and options and predicted[0][1]*100>=hybrid_min:
        after=pushed(trial,options[0])
        if not after.is_game_over():
            sf=engine.analyse(after,'Stockfish',count=1,milliseconds=ms or 120,cancelled=cancelled)
            if sf:
                reply=conditional_reply(trial.copy(stack=False),main,options[0],sf[0].move,alpha,f'{predicted[0][1]:.0%} · SF')
    if cancelled():
        return
    guard=config['guard'] or mode=='Safe'
    risk,coverage=reply_risk(trial,reply,cancelled) if reply and guard else ('','')
    if mode=='Safe' and risk:
        reply=None
    rows[0]=replace(main,reply=reply,live=replace(main.live,risk=risk,coverage=coverage))
    if reply and config['chain']>1:
        send('preview',list(rows))
        seq=extend(engine,trial.copy(stack=False),reply,config['chain'],elo,human,cancelled)
        checked=[]
        branch=trial.copy(stack=False)
        for i,step in enumerate(seq):
            if i and guard:
                warning,ratio=reply_risk(branch,step,cancelled)
                if warning and mode=='Safe':
                    break
                if warning:
                    risk=f'Риск шага {i+1} · {ratio}' if not risk else risk
            checked.append(step)
            for m in step.pv:
                branch.push(m)
        rows[0]=replace(rows[0],live=replace(rows[0].live,risk=risk,sequence=tuple(checked)))
    if cancelled():
        return
    send('result',rows)
    if not ours and config['predict'] and mode!='Tactical':
        for move in options:
            if cancelled():
                return
            child=pushed(trial,move)
            if child.is_game_over():
                continue
            preds=engine.analyse(child,'Maia3' if human else 'Stockfish',elo,depth,1,30,cancelled=cancelled)
            if preds and not cancelled():
                if len(cache)>=256:
                    cache.pop(next(iter(cache)))
                cache[cache_key(child,name,elo,mode,black)]=preds[0]
