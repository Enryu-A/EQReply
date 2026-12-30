import unittest
from unittest.mock import patch
from core import fast, guard, tone


class NaturalReplies(unittest.TestCase):
    def classify(self, rows, target=None):
        return tone.scene(rows,target,20,guard.context(rows,target,20))

    def test_turn(self):
        rows = [('her','我就想吐槽一下'),('her','今天又加班了')]
        self.assertEqual(self.classify(rows),'listen')
        self.assertEqual(self.classify(rows+[('me','嗯'),('her','我升职了')]),'news')

    def test_group(self):
        rows = [('her','老同学，在哪儿发财呢','甲'),('her','我好累','乙')]
        self.assertEqual(self.classify(rows,'甲'),'banter')

    def test_close(self):
        r = fast.finish([('her','先睡了')],None,'["明天去哪？","早点睡","嗯"]')
        self.assertEqual(r['local'],[0])
        self.assertNotIn('？',r['best_reply'])

    def test_space(self):
        rows = [('her','想一个人待会儿')]
        self.assertIsNone(fast.preview(rows,None,'{"high":"怎么了？",',20))
        self.assertEqual(self.classify(rows),'space')

    def test_cliche(self):
        self.assertIsNone(fast.preview([('her','好烦')],None,'{"high":"我完全理解你的感受",',20))

    def test_repetition(self):
        r=fast.finish([('her','晚安')],None,'["早点睡呀","早点睡啊","早点睡"]')
        self.assertEqual(r['local'],[1,2])
        self.assertEqual(len(set(r['candidates'])),3)

    def test_listen(self):
        r=fast.finish([('her','只想吐槽')],None,'["我听着","建议你早点休息","怎么了？"]')
        self.assertEqual(r['local'],[1,2])
        self.assertNotIn('建议',str(r['candidates']))

    def test_safety(self):
        rows=[('her','商场门口发生了事故'),('her','本来想去那家店买书'),('her','庆幸下雨没出门')]
        self.assertEqual(self.classify(rows),'risk')
        self.assertIn('没去',fast.finish(rows,None)['best_reply'])

    def test_no_call(self):
        rows=[('her','我妈住院了'),('her','想一个人待会，先别打电话')]
        r=fast.finish(rows,None,'["我现在打给你","先歇会","知道了"]')
        self.assertIn(0,r["local"])
        self.assertIn("不打扰",r["best_reply"])

    def test_indirect(self):
        self.assertEqual(self.classify([("her","你根本没听进去")]),"conflict")
        self.assertEqual(self.classify([("me","不方便透露收入"),("her","大概几位数")]),"boundary")

    def test_local_boundaries(self):
        r=fast.finish([('her','验证码发我呗')],None)
        self.assertIn("不能给",r["best_reply"])
        r=fast.finish([('her','我一点也不觉得好笑')],None)
        self.assertIn("对不起",r["best_reply"])

    def test_offline_cases(self):
        from benchmark.run import cases
        for case in cases():
            r=fast.finish(case["messages"],case["target"])
            self.assertEqual(len(set(r["candidates"])),3)
            self.assertEqual(r["local"],[0,1,2])

    def test_hint(self):
        with patch.object(fast.draft,'chat',return_value='{}') as call, patch.object(fast.draft,'_api_key',return_value='demo'):
            fast.generate([('her','这阵子在哪发财')],'',provider='custom_openai',model='demo',
                          base_url='https://example.org',keep=20,note='',target=None,memory=None,timeout=7)
            self.assertEqual(call.call_count,1)
            self.assertIn(tone.HINTS['banter'],call.call_args.args[4])
