import time
import unittest
from unittest.mock import patch, Mock
from types import SimpleNamespace as NS
from core import fast, llm


class StreamTests(unittest.TestCase):
    def test_partial(self):
        raw='{"high":"他说的“晚安”呀",'
        for i in range(len(raw)):
            self.assertIsNone(fast.preview([("her","谢谢")],None,raw[:i],20))
        self.assertEqual(fast.preview([("her","谢谢")],None,raw,20)["local"],[1,2])

    def test_empty(self):
        self.assertIsNone(fast.preview([("her","谢谢")],None,'{"high":"",',20))

    def stream(self, stop):
        response=Mock()
        response.__iter__=Mock(return_value=iter([NS(choices=[])] + [
            NS(choices=[NS(delta=NS(content=x))]) for x in (None,"谢","谢")]))
        seen=[]
        with patch.object(llm,"_fast_client") as client:
            client.return_value.chat.completions.create.return_value=response
            result=llm.chat("openai",None,"demo","demo","",["test"],fast=True,
                            on_chunk=seen.append,cancelled=lambda: stop)
        response.close.assert_called_once()
        return result,seen

    def test_chunks(self):
        self.assertEqual(self.stream(False),("谢谢",["谢","谢谢"]))

    def test_cancel(self):
        self.assertEqual(self.stream(True),("",[]))

    def route(self,status,enabled=True,seconds=4):
        err=Exception()
        err.status=status
        with patch.object(fast,"generate",side_effect=[err,"ok"]) as gen:
            try:
                fast.live([], "", deadline=time.monotonic()+seconds,backup=enabled,
                          publish=Mock(),stale=lambda:False,provider="custom_openai",
                          base_url="https://developer.amd.com.cn/radeon/api/v1",
                          model="Qwen3.8-Flash-Next")
            except Exception as e:
                self.assertIs(e,err)
            return [c.kwargs["model"] for c in gen.call_args_list]

    def test_backup(self):
        self.assertEqual(self.route(503),["Qwen3.8-Flash-Next","Gemma-4-31B-IT"])

    def test_single(self):
        for status in [401,403,429,None]:
            self.assertEqual(len(self.route(status)),1)
        self.assertEqual(len(self.route(503,False)),1)
        self.assertEqual(len(self.route(503,seconds=1)),1)
