"""滚动摘要的离线回归。只用标准库、临时存档和模拟模型。"""
import json
import tempfile
import unittest
from unittest.mock import patch

from core import memory


def card(*facts, pending=(), resolved=()):
    return json.dumps(dict(pending=pending, resolved=resolved, facts=facts), ensure_ascii=False)


class SummaryTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.store = memory.MemoryStore(root.name)
        self.chat = "模拟会话"
        self.enterContext(patch("core.jev_client._api_key", return_value="offline"))
        self.model = self.enterContext(patch("core.llm.chat"))

    def append(self, *texts):
        return self.store.append(self.chat, [("her", text) for text in texts])

    def update(self, **kwargs):
        return memory.ensure_summary(self.store, self.chat, provider="custom_openai",
                                     every=1, **kwargs)

    def test_issue_example(self):
        meeting = "- 下周六下午三点在图书馆见面。"
        self.store.set_summary(self.chat, "- 模拟讨论记录。\n" * 119 + meeting)
        lines = self.store.get_summary(self.chat).splitlines()
        self.assertIn(meeting, lines)
        self.assertEqual(lines.count("- 模拟讨论记录。"), 1)

    def test_whole_lines_and_newline_budget(self):
        first = "- [约定] 周六在图书馆见面。"
        last = "- " + "甲" * (memory.SUMMARY_MAX_CHARS - len(first) - 3)
        exact = first + "\n" + last
        self.store.set_summary(self.chat, exact)
        self.assertEqual(len(exact), memory.SUMMARY_MAX_CHARS)
        self.assertEqual(self.store.get_summary(self.chat), exact)
        self.store.set_summary(self.chat, last + "乙\n" + first)
        self.assertEqual(self.store.get_summary(self.chat), first)

    def test_invalid_reply_keeps_last_good_snapshot_for_retry(self):
        self.append("周六见", "我会带笔记")
        self.store.set_summary(self.chat, "- 约定：周六见。", through_id=1)
        previous = self.store.load(self.chat)
        for bad in ("", "- 周六下午三点在", card("带笔记。")[:-1], "{}",
                    "```json\n" + card("带笔记。"), card("说明。") + "额外说明",
                    '{"unchanged":1}', card(42), card("\ud800"), card("带笔记。", resolved=[0]),
                    card("约定：周六见", resolved=[1]), card("。"),
                    card("半句\n换行"), card("带笔记。", resolved=[2]),
                    card("带笔记。", resolved=[True]), card("   "), card(),
                    card(pending=["甲" * memory.SUMMARY_MAX_CHARS])):
            with self.subTest(reply=bad[:30]):
                self.model.return_value = bad
                self.assertEqual(self.update(), previous["summary"]["text"])
                self.assertEqual(self.store.load(self.chat), previous)
                self.assertEqual([m["id"] for m in self.store.unsummarized(self.chat)], [2])
        self.model.return_value = card("带笔记。")
        self.assertIn("带笔记。", self.update())
        self.assertEqual(self.store.summarized_ids(self.chat), {1, 2})

    def test_bilingual_list_boundaries_include_brackets_and_line_breaks(self):
        for size in (1199, 1200, 1201):
            with self.subTest(size=size):
                start = "- [约定] 周六见（图书馆）。\n* Review (draft 2)."
                end = "\n- " + "细" * (size - len(start) - len("\n- （完）。")) + "（完）。"
                text = start + end
                self.assertEqual(len(text), size)
                self.store.set_summary(self.chat, text)
                saved = self.store.get_summary(self.chat)
                self.assertLessEqual(len(saved), 1200)
                self.assertIn(start.splitlines()[0], saved.splitlines())
                self.assertTrue(set(saved.splitlines()) <= set(text.splitlines()))
                if size <= 1200:
                    self.assertEqual(saved, text)

    def test_rebuild_from_originals_only_commits_after_last_chunk(self):
        self.append(*[f"原文 {i}" for i in range(memory.SUMMARY_CHUNK + 1)])
        self.store.set_summary(self.chat, "- 残缺旧记忆…", through_id=1)
        snapshot = self.store.load(self.chat)
        self.model.side_effect = [card("首段。"), "{", card("首段。"), card("完整内容。")]
        for success in (False, True):
            rebuilt = memory.rebuild_summary(self.store, self.chat, snapshot, provider="custom_openai")
            self.assertEqual(rebuilt, success)
            if not success:
                self.assertEqual(self.store.load(self.chat), snapshot)
        self.assertNotIn("残缺旧记忆", self.model.call_args_list[0].args[5][0])
        self.assertIn("首段。", self.model.call_args.args[5][0])
        self.assertEqual(self.store.get_summary(self.chat), "- 完整内容。")
        self.assertEqual(self.store.load(self.chat)["messages"], snapshot["messages"])
        self.assertFalse(self.store.unsummarized(self.chat))

    def test_rebuild_stops_if_the_confirmed_archive_changes(self):
        self.append("第一条")
        self.store.set_summary(self.chat, "旧摘要", through_id=1)
        snapshot = self.store.load(self.chat)

        def late(*args, **kwargs):
            self.append("刚收到")
            return card("过时的结果。")

        self.model.side_effect = late
        for _ in range(2):
            self.assertFalse(memory.rebuild_summary(self.store, self.chat, snapshot, provider="custom_openai"))
        self.model.assert_called_once()
        self.assertEqual(self.store.get_summary(self.chat), "旧摘要")
        self.assertEqual([m["text"] for m in self.store.unsummarized(self.chat)], ["刚收到"])

    def test_multiple_chunks_do_not_lose_or_revive_a_commitment(self):
        meeting = "下周六下午三点在图书馆见面。"
        self.append(*[f"模拟讨论 {n}" for n in range(memory.SUMMARY_CHUNK + 1)])
        self.model.side_effect = [
            card("旧话题。", pending=[meeting]),
            card(*[f"技术话题 {i} " + "甲" * 70 for i in range(22)]),
            card("已改到周日。", resolved=[1], pending=["周日四点在车站见面。"]),
        ]
        saved = self.update()
        self.assertEqual(self.model.call_count, 2)
        self.assertEqual(saved.count(meeting), 1)
        self.assertLessEqual(len(saved), memory.SUMMARY_MAX_CHARS)
        self.assertTrue(all(line.endswith("甲" * 70) for line in saved.splitlines()
                            if "技术话题" in line))
        self.assertEqual(saved, self.store.get_summary(self.chat))
        self.append("改到周日四点在车站见")
        changed = self.update()
        prompt = self.model.call_args.args[5][0]
        self.assertIn("1. - [约定] " + meeting, prompt)
        self.assertNotIn("技术话题 0 ", prompt)
        self.assertIn("技术话题 21 ", prompt)
        self.assertNotIn(meeting, changed)
        self.assertIn("周日四点在车站见面。", changed)
        self.assertEqual(self.store.unsummarized(self.chat), [])

    def test_explicit_no_change_and_cancelling_the_last_commitment(self):
        self.append("明天三点见。")
        self.model.return_value = "```json\n" + card("明天三点见", pending=["明天三点见。"]) + "\n```"
        self.assertEqual(self.update(), "- [约定] 明天三点见。")
        self.append("嗯。")
        self.model.return_value = '{"unchanged":true}'
        self.assertEqual(self.update(), "- [约定] 明天三点见。")
        self.append("取消明天的约定。")
        self.model.return_value = card(resolved=[1])
        self.assertEqual(self.update(), "")
        self.assertEqual(self.store.get_summary(self.chat), "")
        self.assertEqual(self.store.summarized_ids(self.chat), {1, 2, 3})

    def test_unfit_commitments_leave_the_entire_chunk_pending(self):
        self.append("初次约定", "补充约定")
        first = "- [约定] " + "甲" * 600
        self.store.set_summary(self.chat, first, included_ids={1})
        self.model.return_value = card("新话题。", pending=["乙" * 600])
        self.assertEqual(self.update(), first)
        self.assertEqual(self.store.summarized_ids(self.chat), {1})
        too_long = "丙" * (memory.SUMMARY_MAX_CHARS + 1)
        self.assertIsNone(self.store.set_summary(self.chat, too_long, through_id=2))
        self.assertEqual(self.store.get_summary(self.chat), first)

    def test_legacy_commitments_are_not_inferred_from_past_meetings(self):
        previous = "- 上周六在公司见面。\n- 约定：展览已取消。\n- 下周六在图书馆见面。"
        self.store.set_summary(self.chat, previous)
        self.append("今天讨论排期。")
        self.model.return_value = card("在讨论排期。")
        self.assertEqual(self.update(), "- 下周六在图书馆见面。\n- 在讨论排期。")

    def test_non_contiguous_coverage(self):
        self.append("初次消息", "补录内容", "最新消息")
        self.store.set_summary(self.chat, "旧记忆", included_ids={1, 3})
        self.model.side_effect = [None, card("补录后。")]
        self.assertEqual(self.update(), "旧记忆")
        self.assertEqual(self.store.summarized_ids(self.chat), {1, 3})
        self.assertEqual(self.update(), "- 补录后。")
        prompt = self.model.call_args.args[5][0]
        self.assertIn("补录内容", prompt)
        self.assertNotIn("最新消息", prompt)
        self.assertEqual(self.store.summarized_ids(self.chat), {1, 2, 3})

    def test_failed_second_chunk_only_retries_the_tail(self):
        self.append(*[f"话题 {n}" for n in range(memory.SUMMARY_CHUNK)], "最后一条")
        self.model.side_effect = [card("首批。"), '{"facts":["残缺', card("新摘要。")]
        self.assertEqual(self.update(), "- 首批。")
        self.assertEqual(self.store.summarized_ids(self.chat), set(range(1, memory.SUMMARY_CHUNK + 1)))
        self.assertEqual(self.update(), "- 新摘要。")
        self.assertEqual(self.model.call_args_list[1].args, self.model.call_args_list[2].args)
        self.assertEqual(self.store.unsummarized(self.chat), [])

    def test_no_failed_write_advances_the_cursor(self):
        self.append("消息一")
        self.model.return_value = card("准备考试。")
        with patch("core.memory.os.replace", side_effect=OSError("offline")):
            with self.assertRaises(OSError):
                self.update()
        self.assertEqual(self.store.summarized_ids(self.chat), set())
        self.assertEqual(self.update(), "- 准备考试。")
        self.assertEqual(self.store.summarized_ids(self.chat), {1})
