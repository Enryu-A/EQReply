from unittest import TestCase
from core.voice import voice_profile
from core.persona import build_draft_user
from core.questions import build_state


def history(name=None, opener='好呀'):
    return [row for i in range(4) for row in
            [('her', f'周{i}几点有空', name), ('me', opener+f' 私有内容{i}', None)]]


class ProfileTests(TestCase):
    def test_group(self):
        rows = history('A') + history('B','好嘞') + [('her','几点见','B')]
        self.assertIn('好嘞',voice_profile(rows))
        self.assertNotIn('好呀',voice_profile(rows))
        self.assertIn('好呀',voice_profile(rows,'A'))
        self.assertFalse(voice_profile(rows,'C'))
        self.assertFalse(voice_profile(rows+[('her','几点见',None)]))

    def test_insufficient(self):
        self.assertFalse(voice_profile(history()[:4]+[('her','几点见')]))
        self.assertFalse(voice_profile(history()[:2]*5+[('her','几点见')]))
        self.assertFalse(voice_profile(history()+[('her','晚安')]))
        self.assertFalse(voice_profile(history()+[('me','几点见')]))

    def test_filters(self):
        for bad in ('[图片]','https://example.org','密码123456','@老板'):
            rows = history()[:4]+[('her','明天几点'),('me',bad),('her','几点见')]
            self.assertFalse(voice_profile(rows))

    def test_draft_and_rank_only(self):
        rows = history()+[('her','明天几点见'),('her','？')]
        hint = voice_profile(rows)
        self.assertIn('4 次用空格断句',hint)
        self.assertNotIn('私有内容',hint)
        mem = {'voice':hint}
        self.assertIn(hint,build_draft_user(rows,memory=mem))
        self.assertNotIn('voice_hint',build_state(rows,memory=mem)['chat'])
        self.assertEqual(hint,build_state(rows,persona='',memory=mem)['chat']['voice_hint'])

    def test_topic(self):
        rows = [('her','地铁停运'+str(i)) if i%2==0 else ('me','咋了'+str(i)) for i in range(8)]
        self.assertIn('同话题',voice_profile(rows+[('her','地铁停运了')]))

    def test_baseline(self):
        rows = history()+history(opener='好嘞')+[('her','晚安')]
        hint = voice_profile(rows)
        self.assertIn('一般习惯',hint)
        self.assertNotIn('好呀',hint)
        self.assertNotIn('好嘞',hint)
        self.assertFalse(voice_profile(history('A')+history('B')+[('her','晚安','B')]))
