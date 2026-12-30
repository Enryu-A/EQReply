"""只用临时目录、模拟会话和离线 Qt 控件。"""
import queue
import tempfile
import unittest
from unittest.mock import Mock, patch

from PySide6.QtWidgets import QApplication, QMessageBox

import main
from app.contactwin import ContactDialog
from core import fast
from core.contact_profiles import Contact, Profiles, scope


class ContactTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.store = Profiles(root.name)
        self.contact = Contact("wechat", "同名")
        self.fields = dict(relationship="同学", address="阿夏", tone="轻松", boundaries="不聊成绩")

    def test_same_title_requires_a_specific_record(self):
        a = self.store.save(self.contact, "初中", self.fields)
        b = self.store.save(self.contact, "工作", {"address": "夏经理"})
        self.assertNotEqual(a, b)
        self.assertFalse(self.store.confirmed(self.contact, None))
        self.assertEqual(self.store.confirmed(self.contact, a)["称呼"], "阿夏")
        self.assertEqual(self.store.confirmed(self.contact, b), {"称呼": "夏经理"})
        with self.assertRaises(ValueError):
            self.store.save(self.contact, "工作", self.fields)
        self.assertFalse(self.store.confirmed(Contact("kakaotalk", "同名"), a))
        self.assertFalse(self.store.confirmed(Contact("wechat", "其他"), a))

    def test_group_needs_an_explicit_current_target(self):
        members = ["甲", "乙"]
        a = scope("wechat", "群", members, "甲", True)
        uid = self.store.save(a, "甲资料", self.fields)
        for who in (scope("wechat", "群", members, None, True),
                    scope("wechat", "群", members, "丙", True),
                    scope("wechat", "群", members, "甲", False),
                    scope("wechat", "群", members, "乙", True),
                    Contact("wechat", "另一群", "甲"), Contact("wechat", "甲")):
            self.assertFalse(self.store.confirmed(who, uid))
        self.assertEqual(self.store.confirmed(a, uid)["关系"], "同学")

    def test_only_visible_fields_are_used_and_external_changes_require_confirmation(self):
        uid = self.store.save(self.contact, "私有备注", dict(self.fields, inferred="猜测"))
        original = self.store.entries()[uid]
        self.assertNotIn("inferred", original)
        self.assertEqual(set(self.store.confirmed(self.contact, uid)), {"关系", "称呼", "语气偏好", "沟通边界"})
        self.store.save(self.contact, "私有备注", {"tone": "正式"}, uid)
        self.assertFalse(self.store.confirmed(self.contact, uid, expected=original))
        self.assertEqual(self.store.confirmed(self.contact, uid), {"语气偏好": "正式"})

    def test_write_failure_preserves_file(self):
        uid = self.store.save(self.contact, "本机", self.fields)
        before = self.store.path.read_bytes()
        with patch("core.contact_profiles.os.replace", side_effect=OSError("offline")), self.assertRaises(OSError):
            self.store.save(self.contact, "本机", {"tone": "正式"}, uid)
        self.assertEqual(self.store.path.read_bytes(), before)
        self.assertEqual(list(self.store.path.parent.iterdir()), [self.store.path])

    def test_save_edit_apply_and_independent_delete(self):
        win = ContactDialog(self.store, self.contact)
        self.addCleanup(win.close)
        win.inputs["label"].setText("本机")
        win.inputs["address"].setText("阿夏")
        win.save.click()
        self.assertIsNone(win.chosen)
        uid = win.picker.currentData()
        self.assertIsNotNone(uid)
        win.inputs["address"].setText("夏老师")
        self.assertFalse(win.apply.isEnabled())
        win.save.click()
        win.apply.click()
        self.assertEqual(win.chosen, uid)
        self.assertEqual(self.store.confirmed(self.contact, uid), {"称呼": "夏老师"})
        manage = ContactDialog(self.store, None)
        self.addCleanup(manage.close)
        self.assertIsNone(manage.picker.currentData())
        manage.picker.setCurrentIndex(1)
        self.assertFalse(manage.apply.isEnabled())
        with patch.object(QMessageBox, "question", side_effect=[QMessageBox.Cancel, QMessageBox.Yes]):
            manage.remove.click()
            self.assertTrue(self.store.path.exists())
            manage.remove.click()
            self.assertFalse(self.store.path.exists())

    def test_profile_not_passed_to_the_next_draft(self):
        msgs = [("her", "周末有空吗", "甲"), ("her", "别的话题", "乙")]
        for member in ("甲", None):
            rows = msgs if member else [("her", "周末有空吗")]
            with patch.object(fast.draft, "chat", return_value="{}") as call, \
                    patch.object(fast.draft, "_api_key", return_value="demo"):
                for memory in ({"contact": {"称呼": "夏老师"}, "summary": "群内旧事"}, None):
                    fast.generate(rows, "全局人设", provider="custom_openai", model="mock",
                                  base_url="https://example.org", keep=5, note="", target=member,
                                  memory=memory, timeout=5)
            first, second = call.call_args_list
            self.assertIn("全局人设", first.args[4])
            self.assertIn("夏老师", first.args[5][0])
            self.assertNotIn("夏老师", second.args[5][0])
            if member:
                self.assertNotIn("群内旧事", first.args[5][0])
                self.assertNotIn("别的话题", first.args[5][0])

    def test_switch_while_editing_never_calls_the_model(self):
        uid = self.store.save(self.contact, "个人", self.fields)
        state = dict(chat="同名", job=None, app="wechat")
        ui = Mock()
        ui.current_chat.return_value = "同名"
        with patch.multiple(main, ov=ui, state=state, chats={"同名": dict(senders=[], target=None)}, create=True), \
                patch.multiple(main.settings, reply_target=lambda: True, data_dir=lambda: self.store.path.parent), \
                patch("app.contactwin.ContactDialog") as dialog, patch.object(main, "refresh_analysis") as refresh:
            dialog.return_value.chosen = uid
            dialog.return_value.changed = set()
            dialog.return_value.rows = self.store.entries()
            dialog.return_value.exec.side_effect = lambda: state.update(contact_epoch=1)
            main.open_profiles()
            refresh.assert_not_called()
            dialog.return_value.exec.side_effect = None
            main.open_profiles()
            refresh.assert_called_once_with(profile=(self.contact, uid, self.store.confirmed(self.contact, uid)))

    def test_late_result_after_switch_is_ignored(self):
        job = dict(title="同名", profile={"关系": "同学"})
        state = dict(chat="同名", app="wechat", job=job, backfill=False)
        messages, replies = queue.Queue(), queue.Queue()
        messages.put(("chat", "另一会话"))
        replies.put((job, "reply", {"best_reply": "旧称呼"}))
        ui = Mock()
        with patch.multiple(main, q=messages, results=replies, state=state, ov=ui, create=True):
            main.drain()
            main.process_replies()
            self.assertIsNone(state["job"])
            ui.show.assert_not_called()

    def test_applied_profile_does_not_enter_chat_cache_or_automatic_jobs(self):
        title = self.contact.title
        state = dict(chat=title, app="wechat", job=None, backfill=False)
        chat = dict(rev=1, target=None, senders=[], result=None, history=[("her", "周末有空吗")])
        ui = Mock()
        ui.current_chat.return_value = title
        settings = Mock()
        settings.memory_enabled.return_value = False
        settings.has_jev_key.return_value = False
        settings.context.return_value = 10
        replies = queue.Queue()
        fields = {"称呼": "夏老师"}
        with patch.multiple(main, state=state, chats={title: chat}, results=replies,
                            ov=ui, settings=settings, create=True), \
                patch.object(fast, "live", return_value={"local": [], "best_reply": "好的"}) as live:
            main.refresh_analysis(profile=(self.contact, "id", fields))
            main.analyze_bg(state["job"])
            main.process_replies()
            self.assertEqual(live.call_args.kwargs["memory"], {"contact": fields})
            self.assertIsNone(chat["result"])
            ui.show.assert_called_once()
            main.start_analyze(title, chat["history"])
            main.analyze_bg(state["job"])
            self.assertIsNone(live.call_args.kwargs["memory"])
