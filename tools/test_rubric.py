import unittest
from unittest.mock import patch
from core import engine
from core.rubric import questions_for, classify, ordered

class Categories(unittest.TestCase):
    def test_categories(self):
        q=questions_for(3)
        self.assertEqual(len(q),3)
        for question in q.values():
            self.assertEqual(question['type'],'choice')
            self.assertEqual(set(question['criteria']),{'high','medium','low'})

    def test_duplicates(self):
        self.assertEqual(classify(2,{'eq_0':{'choice':'high'},'eq_1':{'choice':'high'}}),['high','high'])
        self.assertEqual(ordered(['high','high','medium'],1),[1,0,2])

    def test_unknown(self):
        self.assertEqual(classify(3,{'eq_1':None,'eq_2':{'choice':'bad'}}),['unrated']*3)

    def run_case(self,second,extra=()):
        with patch.object(engine,'draft_candidates',return_value=['a','b']), patch.object(engine,'ask',side_effect=[{},second,*extra]) as ask:
            out=engine.analyze([('her','hi')],'')
            self.assertEqual(len(ask.call_args_list[1].args[1]),3)
            self.assertNotIn('ratings',out)
            self.assertNotIn('scores',out)
            return out

    def test_prefer_high(self):
        out=self.run_case({'answers':{'eq_0':{'choice':'low'},'eq_1':{'choice':'high'},'best_reply':{'choice':'reply_a'}}})
        self.assertEqual(out['best_reply'],'b')
        self.assertEqual(out['levels'],['low','high'])

    def test_fallback(self):
        old={'answers':{'best_reply':{'choice':'reply_b'}}}
        for out in [self.run_case(old),self.run_case(engine.JevError('invalid',422),[old])]:
            self.assertEqual(out['levels'],['unrated','unrated'])
            self.assertEqual(out['best_index'],1)
