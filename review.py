"""Local expected-points approximation. Scores in a ranking face the mover."""
from dataclasses import dataclass
import math
import chess

COLORS={'best':'#b4ff38','excellent':'#00e6dc','good':'#69df8c',
        'inaccuracy':'#ffce48','bad':'#ff7754','blunder':'#ff455c',
        'miss':'#ff5e65','great':'#35eac6','brilliant':'#23ead5',
        'premove':'#c481ff','':'#5ecfff'}
LABEL={'best':'Лучший','excellent':'Отличный','good':'Хороший',
       'inaccuracy':'Неточность','bad':'Ошибка','blunder':'Зевок',
       'great':'Сильный','brilliant':'Блестящий','miss':'Упущение','':'…'}


def points(score,elo=1500):
    if score.is_mate():
        return float(score.score(mate_score=100000)>0)
    scale=max(145,min(340,300-elo*.05))
    return .5+.5*math.tanh(score.score()/(2*scale))


def grade(loss):
    loss=round(max(0,loss),10)
    if not loss:
        return 'best'
    for limit,name in ((.02,'excellent'),(.05,'good'),(.10,'inaccuracy'),(.20,'bad')):
        if loss<limit:
            return name
    return 'blunder'


def sacrifice(board,move):
    values=(0,1,3,3,5,9,0)
    value=values[board.piece_type_at(move.from_square)]
    taken=values[board.piece_type_at(move.to_square) or 0]
    if value<3 or value<=taken:
        return False
    after=board.copy(stack=False)
    after.push(move)
    for capture in after.generate_legal_captures(to_mask=chess.BB_SQUARES[move.to_square]):
        cost=values[after.piece_type_at(capture.from_square)]
        after.push(capture)
        recapture=any(after.generate_legal_captures(to_mask=chess.BB_SQUARES[move.to_square]))
        after.pop()
        if value>taken+(cost if recapture else 0):
            return True
    return False


def classify(board,move,actual,ranking,mistake=False):
    best=ranking[0][1]
    loss=max(0,best-actual)
    second=ranking[1][1] if len(ranking)>1 else None
    if mistake and best>=.70 and actual<=.55 and loss>=.15:
        return 'miss'
    if loss<.02 and actual>=.47 and second is not None and second<.85 and sacrifice(board,move):
        return 'brilliant'
    if move==ranking[0][0] and second is not None and best>=.45 and best-second>=.15 and second<.65:
        return 'great'
    return grade(loss)


@dataclass(frozen=True)
class Evaluation:
    white: float
    label: str
    mate: int|None
    played: str=''


def score_label(score,turn):
    if score is None:
        return '…'
    white=score if turn else -score
    mate=white.mate()
    return f'{"+" if mate>0 else "−"}M{abs(mate)}' if mate else f'{white.score(mate_score=100000)/100:+.2f}'


def evaluate(score,turn,elo):
    white=score if turn else -score
    return Evaluation(points(white,elo),score_label(score,turn),white.mate())


def opponent_position(board,main,black):
    # The bottom player is about to move: assume they follow the main arrow.
    trial=board.copy(stack=False)
    if trial.turn!=black:
        if not trial.is_legal(main.move):
            return None
        trial.push(main.move)
    return None if trial.is_game_over() else trial


def conditional_reply(trial,main,opponent,reply,opacity,score):
    if not trial.is_legal(opponent):
        return None
    condition=trial.san(opponent)
    trial.push(opponent)
    if trial.is_game_over() or not trial.is_legal(reply):
        return None
    return type(main)(reply,score,condition+' → '+trial.san(reply),opacity/100,
                      'premove',pv=(opponent,reply))


def stockfish_premove(board,main,black,mode,opacity):
    """Use the next pair of moves from the same search iteration as the arrow."""
    if not mode or not opacity or not main.pv or main.pv[0]!=main.move:
        return None
    trial=opponent_position(board,main,black)
    if trial is None:
        return None
    pair=main.pv[1:] if board.turn!=black else main.pv
    forced=trial.legal_moves.count()==1
    if len(pair)<2 or (mode==2 and not forced):
        return None
    return conditional_reply(trial,main,*pair[:2],opacity,'единственный' if forced else 'SF')


def premove(model,board,main,black,elo,threshold,opacity,cancelled):
    """The threshold is for the condition, not the player's choice of reply."""
    if not threshold or not opacity or cancelled():
        return None
    trial=opponent_position(board,main,black)
    if trial is None:
        return None
    if board.turn==black and main.probability is not None:
        opponent,p=main.move,main.probability
    else:
        pred=model.predict(trial,elo,1)
        if not pred:
            return None
        opponent,p=pred[0]
    if (cancelled() or p*100<threshold or not trial.is_legal(opponent)
            or (board.turn==black and opponent!=main.move)):
        return None
    after=trial.copy(stack=False)
    after.push(opponent)
    if after.is_game_over():
        return None
    replies=model.predict(after,elo,1)
    if not replies or cancelled():
        return None
    reply,q=replies[0]
    return conditional_reply(trial,main,opponent,reply,opacity,f'{p:.0%} → {q:.0%}')
