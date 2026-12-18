import unittest
from unittest.mock import patch
from PIL import Image,ImageDraw,ImageFont
import chess
import live,overlay,clockread
from engines import Engines,Suggestion
from tracking import Monitor


class LiveTests(unittest.TestCase):
    def test_all_replies(self):
        for fen in (chess.STARTING_FEN,'r3k2r/ppp2ppp/2npbn2/3qp3/3PP3/2N1BN2/PPP2PPP/R2QK2R b KQkq - 1 11'):
            b=chess.Board(fen)
            with patch.object(live,'pushed',wraps=live.pushed) as push:
                _,ratio=live.reply_risk(b,Suggestion(chess.Move.from_uci('g1f3'),'',''))
                self.assertEqual(int(ratio.split('/')[1]),b.legal_moves.count())
                self.assertEqual({call.args[1] for call in push.call_args_list if call.args[0] is b},set(b.legal_moves))
                self.assertGreater(b.legal_moves.count(),3)

    def test_live_profiles(self):
        e=Engines()
        self.addCleanup(e.close)
        cache={}
        for profile in live.MODES:
            with self.subTest(profile=profile):
                cfg=dict(live.DEFAULTS,profile=profile,chain=3,threats=True,ghost=True,predict=profile=='Hybrid')
                b=chess.Board()
                events=[]
                engine='Maia3' if profile=='Human' else 'Stockfish'
                def run():
                    live.play(e,(b,engine,1500,16,2,55,True,1,70),cfg,cache,
                              lambda k,r:events.append((k,r)),lambda:False)
                run()
                kind,rows=events[-1]
                self.assertEqual(kind,'result')
                if profile=='Tactical':
                    self.assertFalse(rows)
                    continue
                self.assertIn(rows[0].move,b.legal_moves)
                if profile=='Ultra Bullet':
                    self.assertEqual(len(rows),1)
                    self.assertFalse(rows[0].reply)
                if profile=='Hybrid':
                    self.assertEqual(len(cache),20)
                    self.assertEqual(len(rows[0].live.sequence),3)
                    self.assertTrue(rows[0].live.coverage.endswith('/20'))
                    b.push(rows[0].move)
                    events.clear()
                    run()
                    self.assertTrue(events[0][1][0].live.cached)
                overlay.decorate((0,0,500),rows,True)

    def test_clock(self):
        for fg,bg in [(0,255),(255,25)]:
            for family in ['segoeuib.ttf','arialbd.ttf','consolab.ttf']:
                frame=Image.new('L',(188,65),bg)
                ImageDraw.Draw(frame).text((4,2),'1:34',font=ImageFont.truetype(family,28),fill=fg)
                self.assertEqual(clockread.read_clock(frame),94)
        self.assertIsNone(clockread.read_clock(Image.new('L',(120,32),255)))

    def test_mate(self):
        b=chess.Board()
        for u in ['f2f3','e7e5','g2g4']:
            b.push_uci(u)
        self.assertTrue(live.threats(b,True,True)[1])

    def test_risk(self):
        b=chess.Board('4k3/8/8/4p3/8/8/8/3QK3 w - - 0 1')
        self.assertGreater(live.loss(b,chess.Move.from_uci('d1d4')),0)
