import unittest
from dataclasses import replace
from unittest.mock import Mock
import chess
import chess.engine
import numpy as np
from engines import Engines,Suggestion,stockfish_lines
from review import points,grade,classify,premove,Evaluation,LABEL
from overlay import badges,decorate,icon,paint,bar_image
from review import score_label,stockfish_premove
from overlay import reply_offset


def hint(uci):
    return Suggestion(chess.Move.from_uci(uci),'','')


class ReviewTests(unittest.TestCase):
    def test_move_scores(self):
        self.assertEqual(score_label(chess.engine.Cp(47),True),'+0.47')
        self.assertEqual(score_label(chess.engine.Cp(47),False),'-0.47')
        self.assertEqual(score_label(chess.engine.Mate(3),False),'−M3')

    def test_fixed_score_perspective(self):
        for score,label in [(chess.engine.Cp(230),'+2.30'),(chess.engine.Cp(-230),'-2.30'),
                            (chess.engine.Mate(4),'+M4'),(chess.engine.Mate(-4),'−M4')]:
            board=chess.Board()
            for uci in ('e2e4','e7e5'):
                move=board.parse_uci(uci)
                raw=score if board.turn else -score
                info=dict(pv=[move],score=chess.engine.PovScore(raw,board.turn))
                lines=stockfish_lines(board,[info],1)
                self.assertEqual(lines[0].raw,raw)
                self.assertEqual(lines[0].score,label)
                self.assertEqual(Engines().review(board,lines,lines,1500,False)[0].evaluation.label,label)
                board.push(move)

    def test_points(self):
        self.assertEqual(points(chess.engine.Cp(0)),.5)
        self.assertEqual(points(chess.engine.Mate(-2)),0)
        self.assertAlmostEqual(points(chess.engine.Cp(-140))+points(chess.engine.Cp(140)),1)
        self.assertEqual([grade(i) for i in [0,.001,.02,.05,.10,.20,1]],
                         ['best','excellent','good','inaccuracy','bad','blunder','blunder'])
        for key in LABEL:
            if key:
                self.assertIsNotNone(icon(key,26))

    def test_special(self):
        b=chess.Board()
        a,c=hint('e2e4').move,hint('d2d4').move
        r=[(a,.8),(c,.4)]
        self.assertEqual(classify(b,a,.8,r),'great')
        self.assertEqual(classify(b,c,.4,r,True),'miss')
        b=chess.Board('4k3/8/4p3/8/8/8/8/3QK3 w - - 0 1')
        sacrifice=hint('d1d5').move
        self.assertEqual(classify(b,sacrifice,.7,[(sacrifice,.7),(a,.6)]),'brilliant')

    def test_premove(self):
        b=chess.Board()
        model=Mock()
        main=hint('e2e4')
        for black,path in [(False,['e7e5','g1f3']),(True,['e2e4','e7e5'])]:
            model.predict.side_effect=[[(hint(u).move,.75)] for u in path]
            reply=premove(model,b,main,black,1500,75,60,lambda:False)
            self.assertEqual(reply.move.uci(),path[-1])
            self.assertEqual(reply.opacity,.60)
            model.predict.side_effect=[[(hint(path[0]).move,.74)]]
            self.assertIsNone(premove(model,b,main,black,1500,75,60,lambda:False))
        self.assertEqual(b.fen(),chess.STARTING_FEN)

    def test_maia_opponent_threshold(self):
        board=chess.Board()
        model=Mock()
        main=replace(hint('e2e4'),probability=.65)
        model.predict.return_value=[(hint('c7c5').move,.18)]
        reply=premove(model,board,main,True,1550,60,70,lambda:False)
        self.assertEqual(reply.san,'e4 → c5')
        self.assertEqual(reply.score,'65% → 18%')
        self.assertEqual(model.predict.call_count,1)
        self.assertIsNone(premove(model,board,main,True,1550,70,70,lambda:False))
        self.assertIsNone(premove(model,board,main,True,1550,60,70,lambda:True))

    def test_sf_both_sides(self):
        b=chess.Board()
        pv=tuple(hint(u).move for u in ('e2e4','e7e5','g1f3'))
        main=replace(hint('e2e4'),pv=pv)
        self.assertEqual(stockfish_premove(b,main,False,1,65).move,pv[2])
        self.assertEqual(stockfish_premove(b,main,True,1,65).move,pv[1])
        for mode,opacity in [(0,65),(2,65),(1,0)]:
            self.assertIsNone(stockfish_premove(b,main,True,mode,opacity))
        b.push_uci('d2d4')
        self.assertIsNone(stockfish_premove(b,main,False,1,65))

    def test_sf_forced(self):
        b=chess.Board('7k/8/5K2/8/8/8/8/7R b - - 0 1')
        pv=(hint('h8g8').move,hint('h1h8').move)
        main=replace(hint('h8g8'),pv=pv)
        self.assertEqual(stockfish_premove(b,main,False,2,70).move,pv[1])
        self.assertIsNone(stockfish_premove(b,replace(main,pv=pv[:1]),False,2,70))

    def test_offset(self):
        move=hint('e2e4')
        reply=replace(hint('e3e5'),grade='premove')
        self.assertNotEqual(reply_offset(800,[move,reply],reply,False),(0,0))
        self.assertEqual(reply_offset(800,[hint('g1f3'),reply],reply,False),(0,0))

    def test_real_continuations(self):
        engine=Engines()
        self.addCleanup(engine.close)
        b=chess.Board()
        for name in ['Stockfish','Maia3']:
            for black in [False,True]:
                main=engine.combined(b,name,1500,16,1,80,black,1,70,
                                     lambda _:None,lambda:False)[0]
                trial=b.copy()
                if trial.turn!=black:
                    trial.push(main.move)
                self.assertIsNotNone(main.reply)
                for move in main.reply.pv:
                    self.assertIn(move,trial.legal_moves)
                    trial.push(move)
                self.assertEqual(trial.turn,black)

    def test_overlay(self):
        for i,suffix in enumerate(['ход','хода','хода','хода','ходов'],1):
            ev=Evaluation(.75,'+M',i)
            for piece in 'qrbn':
                h=replace(hint('a7a8'+piece),grade='best',evaluation=ev)
                self.assertEqual([t for t,c in badges([h])],[f'Мат в {i} {suffix}','= '+piece.upper()])
        for black in [True,False]:
            area,img=decorate((150,0,500),[h],black)
            self.assertEqual(area[0]+img.width,650)
            data=np.asarray(img)
            self.assertTrue(np.all(data[:,:,:3]<=data[:,:,3:]))
            area,img=bar_image(area,ev.white,black,(0,0,1200,850))
            self.assertLess(area[0]+img.width,150)
            self.assertEqual(img.getpixel((3,250))[0]>150,True)
            self.assertEqual(img.getpixel((3,30))[0]>150,black)
            data=np.asarray(img)
            self.assertTrue(np.all(data[:,:,:3]<=data[:,:,3:]))
        self.assertFalse(badges([replace(hint('e2e4'),evaluation=Evaluation(.9,'+M6',6))]))

    def test_combined(self):
        e=Engines()
        self.addCleanup(e.close)
        b=chess.Board()
        previews=[]
        def run():
            return e.combined(b,'Maia3',1500,16,3,80,False,75,65,previews.append,lambda:False)
        lines=run()
        self.assertIsNone(previews[0][0].evaluation)
        self.assertTrue(all(h.grade and h.evaluation and '%' in h.score for h in lines))
        b.push_uci('e2e4')
        lines=run()
        self.assertTrue(lines[0].evaluation.played)
        self.assertTrue(all(h.move in b.legal_moves for h in lines))


if __name__=='__main__':
    unittest.main()
