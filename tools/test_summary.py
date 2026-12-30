"""Offline regression tests for #1. Never load a user archive or an API key."""
import json
import queue
import tempfile
import unittest
from unittest.mock import Mock, patch

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from app.archivewin import ArchiveWindow
from core import memory, llm, jev_client
import main


class SummaryTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.store = memory.MemoryStore(root.name)
        self.store.append("演示", [("her", "旧消息"), ("her", "新消息")])
        self.store.set_summary("演示", "旧摘要", included_ids=[1])

    def test_boundary(self):
        for n in (1199, 1200, 1201):
            tail = "- 约好周五见面（Room B）。"
            text = "- " + "甲" * (n-len(tail)-4) + "。\n" + tail
            self.assertEqual(len(text), n)
            self.store.set_summary("演示", text)
            self.assertEqual(self.store.get_summary("演示"), text if n <= 1200 else tail)

    def test_original_repro(self):
        text = "- 模拟讨论记录。\n" * 119 + "- 下周六下午三点在图书馆见面。"
        self.assertEqual(len(text), 1206)
        self.store.set_summary("演示", text)
        self.assertTrue(self.store.get_summary("演示").endswith("在图书馆见面。"))

    def test_meeting_survives_distinct_discussion_lines(self):
        meeting = "- 下周六下午三点在图书馆见面。"
        text = "".join(f"- 模拟讨论记录{i:03}。\n" for i in range(92)) + meeting
        self.assertGreater(len(text), memory.SUMMARY_MAX_CHARS)
        saved = memory.fit_summary(text)
        self.assertLessEqual(len(saved), memory.SUMMARY_MAX_CHARS)
        self.assertIn(meeting, saved.splitlines())
        self.assertTrue(set(saved.splitlines()) <= set(text.splitlines()))

    def test_cancelled_meeting_does_not_displace_a_live_one(self):
        old = "- 约定已取消。" + "甲" * 1178 + "。"
        live = "- 下周六下午三点在图书馆见面。"
        self.assertEqual(memory.fit_summary(old + "\n" + live), live)

    def test_commitment_overflow_keeps_the_batch_retryable(self):
        old = self.store.load("演示")
        promises = [f"约定：第{i:03}位同学周六在图书馆见面。" for i in range(80)]
        with patch.object(jev_client, "_api_key", return_value="demo"), \
                patch.object(llm, "chat", side_effect=[json.dumps(promises), '["约好周六见面。"]']):
            with self.assertRaises(memory.SummaryError):
                memory.ensure_summary(self.store, "演示", provider="custom_openai", every=1)
            self.assertEqual(self.store.load("演示"), old)
            self.assertEqual([m["id"] for m in self.store.unsummarized("演示")], [2])
            memory.ensure_summary(self.store, "演示", provider="custom_openai", every=1)
        self.assertFalse(self.store.unsummarized("演示"))
        self.assertEqual(self.store.get_summary("演示"), "- 约好周六见面。\n旧摘要")

    def test_language(self):
        self.assertEqual(memory.parse_summary('["见面（Room A）。","OK!","OK!"]'),
                         "- 见面（Room A）。\n- OK!")

    def test_incomplete(self):
        for raw in ('["未闭合。"', '["缺少括号（例。"]', '["半句"]', '[]', '[""]',
                    '["完整。","后半条（如"]', '["' + "长" * 1200 + '。"]'):
            with self.subTest(raw=raw[:10]), self.assertRaises(memory.SummaryError):
                memory.parse_summary(raw)

    def test_bad_response_keeps_cursor(self):
        old = self.store.load("演示")
        with patch.object(jev_client, "_api_key", return_value="demo"), \
                patch.object(llm, "chat", side_effect=['["不完整', '["重新生成成功。"]']) as chat:
            with self.assertRaises(memory.SummaryError):
                memory.ensure_summary(self.store, "演示", provider="custom_openai", every=1)
            self.assertEqual(self.store.load("演示"), old)
            memory.ensure_summary(self.store, "演示", provider="custom_openai", every=1)
            self.assertEqual(chat.call_count, 2)
        self.assertEqual(self.store.unsummarized("演示"), [])
        self.assertEqual(self.store.get_summary("演示"), "旧摘要\n- 重新生成成功。")

    def test_rebuild_atomic(self):
        old = self.store.load("演示")
        with patch.object(memory, "SUMMARY_CHUNK", 1), patch.object(
                memory, "summarize_messages", side_effect=["第一批。", memory.SummaryError()]):
            with self.assertRaises(memory.SummaryError):
                memory.rebuild_summary(old["messages"], cancelled=lambda:False)
        self.assertEqual(old, self.store.load("演示"))

    def test_rebuild_worker(self):
        results = queue.Queue()
        done = Mock()
        messages = self.store.load("演示")["messages"]
        with patch.multiple(main, memory_store=self.store, summary_result=results, summary_jobs=set()), \
                patch.multiple(main.settings, memory_enabled=lambda:True, has_llm_key=lambda:True,
                               draft_model=lambda:"demo", draft_provider=lambda:"custom_openai",
                               draft_base_url=lambda:"", thinking=lambda:False), \
                patch.object(memory, "summarize_messages", return_value="完整的新摘要。") as model:
            main.start_rebuild("演示", messages, done)
            kind, title, info = results.get(timeout=3)
            self.assertEqual(kind,"rebuild")
            self.assertEqual(model.call_args.args[0], "")
            self.store.append("演示", [("her","后来收到的消息")])
            main.finish_rebuild(title, info)
            done.assert_called_once_with("演示", "摘要已重建")
            self.assertEqual(self.store.get_summary(title), "完整的新摘要。")
            self.assertEqual(self.store.load(title)["messages"][:2], messages)
            self.assertEqual(len(self.store.unsummarized(title)), 1)
            self.assertFalse(main.summary_jobs)

    def test_deleted_during_rebuild(self):
        for title in ("演示", None):
            self.store.append("演示", [("her", "模拟消息")])
            before = self.store.summary_revision("演示")
            messages = self.store.load("演示")["messages"]
            self.store.clear(title)
            self.store.append("演示", [("her", "新记录")])
            with patch.object(main, "memory_store", self.store):
                main.finish_rebuild("演示", ("旧摘要", messages,
                    lambda: self.store.summary_revision("演示") != before, Mock()))
            self.assertEqual(self.store.get_summary("演示"), "")

    def test_rebuild_confirmation(self):
        app = QApplication.instance() or QApplication([])
        start = Mock()
        win = ArchiveWindow(self.store, on_rebuild=start)
        QTimer.singleShot(0, lambda: app.activeModalWidget().defaultButton().click())
        win.rebuildButton.click()
        start.assert_not_called()
        def confirm():
            box = app.activeModalWidget()
            next(b for b in box.buttons() if b.text()=="重建摘要").click()
        QTimer.singleShot(0, confirm)
        win.rebuildButton.click()
        self.assertFalse(win.rebuildButton.isEnabled())
        start.call_args.args[2]("演示","重建失败")
        self.assertTrue(win.rebuildButton.isEnabled())
        self.assertEqual(win.summaryBox.toPlainText(), "旧摘要")
        win.close()
