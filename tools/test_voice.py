"""Offline checks for the natural reply prompts. Run with python -m unittest tools.test_voice."""
import unittest

from core.persona import build_draft_user, build_draft_system, rhythm_hint
from core.questions import build_rank_question


class VoiceTests(unittest.TestCase):
    def test_sparse(self):
        messages = [('me', 'a')] * 8 + [('her', 'abc?')] * 8
        self.assertNotIn('本人短消息节奏', build_draft_user(messages))

    def test_only_own_short_messages(self):
        messages = [('me', t) for t in ['a', 'bb', 'a b', 'abc?', 'abcde', 'a', 'https://example.org']]
        messages += [('her', 'test?')] * 9
        prompt = build_draft_user(messages)
        self.assertIn('5 条去重短句长度中位数 3 字符，1 条用空格停顿，1 条以问号收尾', prompt)
        self.assertIn('2.5 字符', rhythm_hint(['a','bb','cc','abc','aaaa','abcde']))

    def test_no_forced_disagreement(self):
        prompt = build_draft_system('')
        self.assertNotIn('至少有一条不要顺着对方', prompt)
        self.assertIn('自然同意和拒绝都可以', prompt)
        self.assertIn('绝不自动发送', prompt)

    def test_rank(self):
        rank = build_rank_question(['行', '那你说怎么办'])['best_reply']
        self.assertIn('forced disagreement', rank['instructions'])
        self.assertEqual(list(rank['criteria'].values()), ['行', '那你说怎么办'])
