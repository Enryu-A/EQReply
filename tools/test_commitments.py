"""Offline coverage for PR #5 integration on top of the V1.4.4 archive locks."""
import json
import tempfile
import threading
import unittest
from unittest.mock import patch

from core import memory, jev_client, llm


def delta(pending=(), resolved=(), facts=(), **extra):
    return json.dumps(dict(pending=pending, resolved=resolved, facts=facts, **extra))


class CommitmentTests(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.store = memory.MemoryStore(root)
        self.enterContext(patch.object(jev_client, "_api_key", return_value="demo"))
        self.model = self.enterContext(patch.object(llm, "chat"))
        self.title = "模拟聊天"

    def update(self, text, response):
        self.store.append(self.title, [("her", text)])
        self.model.return_value = response
        return memory.ensure_summary(self.store, self.title, provider="custom_openai", every=1)

    def test_reschedule_cancel_keep_unrelated(self):
        self.update("约一下", delta(["周六看展。","周一还书。"], facts=["喜欢绿茶。"]))
        changed = self.update("看展改周日", delta(["周日看展。"], [1]))
        self.assertNotIn("周六", changed)
        self.assertIn("周一还书", changed)
        self.assertIn("周日看展", changed)
        same = self.update("好", '{"unchanged":true}')
        self.assertEqual(changed, same)
        self.assertEqual(self.update("都取消", delta(resolved=[1,2])), "- 喜欢绿茶。")
        self.assertEqual(self.store.unsummarized(self.title), [])

    def test_cancel_only_commitment(self):
        self.update("约一下", delta(["周六见面。"]))
        self.assertEqual(self.update("取消", delta(resolved=[1])), "")
        self.assertEqual(self.store.get_summary(self.title), "")
        self.assertEqual(self.store.summarized_ids(self.title), {1,2})

    def test_old_text_and_changed_fact(self):
        old = "- 双方约好周六去图书馆。\n- 对方喜欢茶。\n- 对方喜欢画画。"
        prompt = memory.build_summary_user(old, [])
        self.assertIn("1. - 双方约好", prompt)
        self.assertIn("2. - 对方喜欢画画", prompt)
        result = memory.parse_summary(delta(resolved=[1], facts=["现在喜欢咖啡。"], obsolete=[1]), old)
        self.assertEqual(result, "- 对方喜欢画画。\n- 现在喜欢咖啡。")

    def test_bad_delta_rolls_back(self):
        self.update("旧安排", delta(["周六见面。"]))
        for response in [delta(resolved=[True]), delta(resolved=[2]), delta(resolved=[1,1]),
                         delta(["周六见面。"], [1]), delta(facts=["周五在（如"]),
                         delta(facts=["他说（没说完。"]), delta(), '{"unchanged":1}',
                         delta(["甲"*650+"。","乙"*650+"。"])]:
            with self.subTest(response=response[:40]), self.assertRaises(memory.SummaryError):
                self.update("新安排", response)
            self.assertEqual(self.store.summarized_ids(self.title), {1})
            self.assertEqual(self.store.get_summary(self.title), "- [约定] 周六见面。")

    def test_empty_result_is_not_a_cancellation(self):
        self.update("约一下", delta(["周六见面。"]))
        with patch.object(memory, "summarize_messages", return_value=""):
            with self.assertRaises(memory.SummaryError):
                self.update("新消息", "")
        self.assertEqual(self.store.get_summary(self.title), "- [约定] 周六见面。")
        self.assertEqual(self.store.summarized_ids(self.title), {1})

    def test_three_batches(self):
        self.store.append(self.title, [("her", str(i)) for i in range(3)])
        self.model.side_effect = [delta(["明天还书。"]), delta(facts=[
            f"话题{i} " + "甲"*100 + "。" for i in range(20)]), '{"unchanged":true}']
        with patch.object(memory, "SUMMARY_CHUNK", 1):
            saved = memory.ensure_summary(self.store, self.title, provider="custom_openai",
                                          every=1, max_chunks=3)
        last_prompt = self.model.call_args.args[5][0]
        self.assertIn("1. - [约定] 明天还书。", last_prompt)
        self.assertIn("话题19 ", last_prompt)
        self.assertNotIn("话题0 ", last_prompt)
        self.assertEqual(self.store.get_summary(self.title), saved)
        self.assertLessEqual(len(saved),1200)

    def test_rebuild_batches(self):
        self.model.side_effect = [delta(["周五游泳。"], facts=["怕冷。"]),
                                  delta(["周六游泳。"], [1])]
        with patch.object(memory, "SUMMARY_CHUNK", 1):
            result = memory.rebuild_summary([dict(who="her", text=s) for s in ("周五","改周六")],
                                            provider="custom_openai", cancelled=lambda:False)
        self.assertEqual(result,"- [约定] 周六游泳。\n- 怕冷。")

    def test_append_while_summarizing(self):
        self.store.append(self.title, [("her","第一条")])
        ready, go = threading.Event(), threading.Event()
        def wait_for_append(*args, **kwargs):
            ready.set()
            self.assertTrue(go.wait(4))
            return delta(["本周还书。"])
        self.model.side_effect = wait_for_append
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(1) as pool:
            task = pool.submit(memory.ensure_summary, self.store, self.title,
                               provider="custom_openai", every=1, max_chunks=1)
            self.assertTrue(ready.wait(4))
            self.store.append_live(self.title, [("her","第二条")])
            go.set()
            self.assertIn("本周还书",task.result(timeout=4))
        self.assertEqual([m["text"] for m in self.store.unsummarized(self.title)], ["第二条"])
        self.assertEqual(len(self.store.load(self.title)["messages"]),2)
