"""One background worker for both local engines. Obsolete searches are stopped."""
import subprocess
from dataclasses import dataclass, replace
from review import evaluate, points, classify, premove, stockfish_premove, score_label
from time import perf_counter

import chess
import chess.engine
from maia import Maia
from vision import HERE


@dataclass(frozen=True)
class Suggestion:
    move: chess.Move
    score: str
    san: str
    opacity: float = .78
    grade: str = ''
    raw: object = None
    evaluation: object = None
    reply: object = None
    pv: tuple = ()
    probability: float | None = None
    live: object = None


def strength(score):
    # Mate supersedes a material advantage. A shorter winning mate and a
    # longer defence are preferable to the player about to move.
    if score.is_mate():
        n = score.mate()
        return (100000 if n > 0 else -100000) - 70*n
    return score.score()


def stockfish_lines(board, infos, count):
    ranked = {}
    variations = {}
    for info in infos:
        if not info.get('pv') or 'score' not in info:
            continue
        move = info['pv'][0]
        if move in board.legal_moves:
            ranked[move] = info['score'].pov(board.turn)
            variations[move] = tuple(info['pv'][:3])
    result = []
    for move,score in sorted(ranked.items(),key=lambda item:strength(item[1]),reverse=True)[:count]:
        if not result:
            best = strength(score)
        loss = best - strength(score)
        opacity = .12 + .66 / (1 + loss/90)
        # Rank for the mover, but display every score from White's perspective.
        label = score_label(score,board.turn)
        result.append(Suggestion(move,label,board.san(move),opacity,raw=score,pv=variations[move]))
    return result


def maia_lines(board, predictions):
    best = max((p for _,p in predictions),default=1) or 1
    return [Suggestion(m,f'{p*100:.1f}%',board.san(m),.12+.66*(p/best)**.60,probability=p)
            for m,p in predictions]


class Engines:
    def __init__(self):
        self.stockfish = self.maia = self.search = None
        self.last_maia = None
        self.history={}

    def _maia(self):
        if self.maia is None:
            self.maia = Maia(HERE / 'maia5.npz')
        return self.maia

    def _stockfish(self):
        if self.stockfish is None:
            self.stockfish = chess.engine.SimpleEngine.popen_uci(
                str(HERE / 'stockfish.exe'), creationflags=subprocess.CREATE_NO_WINDOW,
                timeout=12)
            self.stockfish.configure({'Threads':2, 'Hash':64})
        return self.stockfish

    def warm_up(self):
        # Called in the same executor as analyse. A missing engine should not
        # prevent using the other; errors on demand are shown on the panel.
        for load in (lambda:self._maia().predict(chess.Board(),1500,1),
                     lambda:self.analyse(chess.Board(),'Stockfish',count=1,milliseconds=25)):
            try:
                load()
            except (OSError,ValueError,chess.engine.EngineError,TimeoutError):
                continue

    def stop(self):
        # SimpleAnalysisResult.stop() is explicitly safe from the GUI thread.
        current = self.search
        if current:
            try:
                current.stop()
            except chess.engine.EngineTerminatedError:
                pass

    def analyse(self, board, engine, elo=1500, depth=16, count=3, milliseconds=None,
                preview=None, cancelled=lambda:False, roots=None):
        if not board.is_valid():
            raise ValueError('Недопустимая позиция')
        if board.is_game_over() or cancelled():
            return []
        if engine == 'Maia3':
            key = board.fen(),elo
            if self.last_maia is None or self.last_maia[0]!=key:
                self.last_maia = key,self._maia().predict(board,elo,3)
            return maia_lines(board,self.last_maia[1][:count])

        sf = self._stockfish()
        if cancelled():
            return []
        limit = (chess.engine.Limit(time=milliseconds/1000) if milliseconds is not None
                 else chess.engine.Limit(depth=depth,time=3))
        want = min(count,len(roots) if roots else board.legal_moves.count())
        start = perf_counter()
        flags = chess.engine.INFO_BASIC | chess.engine.INFO_PV | chess.engine.INFO_SCORE
        # Only commit a set of MultiPV lines once the iteration is complete.
        # Otherwise a stopped search can present the same move in two ranks.
        iteration,complete = {},[]
        try:
            with sf.analysis(board,limit,multipv=want,info=flags,root_moves=roots) as search:
                self.search = search
                if cancelled():
                    return []
                for info in search:
                    if cancelled():
                        return []
                    if not info.get('pv') or 'score' not in info:
                        continue
                    d = info.get('depth',0)
                    batch = iteration.setdefault(d,{})
                    batch[info.get('multipv',1)] = info
                    if len(batch)!=want:
                        continue
                    complete = list(batch.values())
                    if preview and (d>=7 or perf_counter()-start>=.035):
                        preview(stockfish_lines(board,complete,want))
                        preview=None
                return stockfish_lines(board,complete or search.multipv,want)
        except chess.engine.EngineTerminatedError:
            self.stockfish = None
            raise
        finally:
            self.search=None

    def review(self,board,lines,base,elo,remember=False):
        if not base:
            return lines
        ranking=[(h.move,points(h.raw,elo)) for h in base]
        ev=evaluate(base[0].raw,board.turn,elo)
        mistake=False
        if board.move_stack:
            prev=board.copy()
            played=prev.pop()
            prior=self.history.get((prev.fen(),elo))
            if prior:
                ranks,earlier=prior
                actual=dict(ranks).get(played,1-ranking[0][1])
                mistake=ranks[0][1]-actual>=.10
                ev=replace(ev,played=classify(prev,played,actual,ranks,earlier))
        if remember:
            self.history[board.fen(),elo]=(ranking,mistake)
            if len(self.history)>64:
                self.history.pop(next(iter(self.history)))
        return [replace(h,evaluation=ev,grade=classify(board,h.move,points(h.raw,elo),ranking,mistake)
                        if h.raw is not None else '') for h in lines]

    def combined(self,board,engine,elo,depth,count,ms,black,threshold,opacity,preview,cancelled):
        if engine=='Stockfish':
            def decorate(h,complete=False):
                result=self.review(board,h[:count],h,elo,complete)
                if result and not cancelled():
                    reply=stockfish_premove(board,result[0],black,threshold,opacity)
                    result[0]=replace(result[0],reply=reply)
                return result
            base=self.analyse(board,engine,elo,depth,max(2,count),ms,
                  lambda h:preview(decorate(h)),cancelled)
            if not base or cancelled():
                return []
            # A shallow iteration or a transposition can truncate the PV.
            # Keep the first hint on screen during a bounded continuation search.
            needed=3 if board.turn!=black else 2
            if threshold and opacity and len(base[0].pv)<needed:
                preview(decorate(base))
                trial=board.copy(stack=False)
                pv=base[0].pv
                for move in pv:
                    if not trial.is_legal(move):
                        return decorate(base,True)
                    trial.push(move)
                if not trial.is_game_over() and not cancelled():
                    rest=self.analyse(trial,engine,elo,depth,1,min(ms or 100,100),cancelled=cancelled)
                    if rest:
                        base[0]=replace(base[0],pv=(pv+rest[0].pv)[:needed])
            return decorate(base,not cancelled())
        lines=self.analyse(board,engine,elo,depth,count,ms,cancelled=cancelled)
        if not lines or cancelled():
            return lines
        preview(list(lines))
        reply=premove(self._maia(),board,lines[0],black,elo,threshold,opacity,cancelled)
        if reply:
            lines[0]=replace(lines[0],reply=reply)
            preview(list(lines))
        try:
            base=self.analyse(board,'Stockfish',elo,depth,3,ms or 450,cancelled=cancelled)
            if not base or cancelled():
                return lines
            scores={h.move:h.raw for h in base}
            def rated(complete):
                updated=[replace(h,raw=scores.get(h.move)) for h in lines]
                return self.review(board,updated,base,elo,complete)
            missing=[m.move for m in lines if m.move not in scores]
            if missing:
                preview(rated(False))
                extra=self.analyse(board,'Stockfish',elo,depth,len(missing),ms or 300,
                                   cancelled=cancelled,roots=missing)
                scores.update((h.move,h.raw) for h in extra)
            return rated(not cancelled())
        except (OSError,chess.engine.EngineError,TimeoutError):
            return lines

    def close(self):
        if self.stockfish:
            try:
                self.stockfish.quit()
            except Exception:
                self.stockfish.close()
            self.stockfish = None
