"""只用临时文件和虚构会话验证本地记忆分层。"""
from datetime import date
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

from core import memory, memory_layers


class LayerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = memory.MemoryStore(tmp.name)
        self.chat = "模拟甲"

    def save(self, lines, *texts):
        self.store.append(self.chat, [("her", t) for t in texts])
        self.store.set_summary(self.chat, "\n".join(lines), through_id=9999)
        return self.store.load(self.chat)["summary"]["layers"]

    def update(self, messages, **delta):
        self.store.append(self.chat, [("her", t) for t in messages])
        response = json.dumps(dict({"pending": [], "resolved": [], "facts": []}, **delta))
        with patch("core.jev_client._api_key", return_value="offline"), \
                patch("core.llm.chat", return_value=response) as model:
            memory.ensure_summary(self.store, self.chat, provider="custom_openai", every=1)
        model.assert_called_once()
        return model.call_args.args[5][0]

    def rebuild(self, *responses, size=1):
        import main
        messages = self.store.load(self.chat)["messages"]
        with patch.object(memory, "SUMMARY_CHUNK", size), \
                patch("core.jev_client._api_key", return_value="offline"), \
                patch("core.llm.chat", side_effect=[json.dumps(r) for r in responses]) as model:
            text = memory.rebuild_summary(messages, provider="custom_openai", cancelled=lambda: False)
        self.assertEqual(model.call_count, len(responses))
        with patch.object(main, "memory_store", self.store):
            main.finish_rebuild(self.chat, (text, messages, lambda: False,
                                           lambda _, status: self.assertEqual(status, "摘要已重建")))

    def test_rebuild_retains_resolution_across_chunks_and_retrieval(self):
        import main
        meeting = "周六在图书馆见面。"
        self.store.append(self.chat, [("her", s) for s in (meeting, "取消吧。", "最近在看展。")])
        self.rebuild(dict(pending=[meeting], resolved=[], facts=[]),
                     dict(pending=[], resolved=[1], facts=[]), ["[近期] 最近在看展。"])
        hits = self.store.retrieve(self.chat, ["图书馆"])
        self.assertEqual([m["id"] for m in hits], [1])  # 原文仍然在
        with patch.object(main, "memory_store", self.store), \
                patch.multiple(main.settings, memory_enabled=lambda: True, semantic_enabled=lambda: False,
                               context=lambda: 1, retrieval_top_k=lambda: 5), \
                patch.object(main, "voice_profile", return_value=""):
            self.assertIsNone(main.prepare_memory(self.chat, [("her", "图书馆？")]))
        self.assertIn("已结束", memory_layers.describe(self.store.load(self.chat), "events"))

    def test_rebuild_of_last_cancellation_commits_empty_display(self):
        meeting = "周日开会。"
        self.save(["- [约定] " + meeting], meeting)
        self.store.append(self.chat, [("her", "不开了。")])
        self.rebuild(dict(pending=[meeting], resolved=[], facts=[]),
                     dict(pending=[], resolved=[1], facts=[]))
        self.assertEqual(self.store.get_summary(self.chat), "")
        self.assertFalse(self.store.unsummarized(self.chat))
        hits = self.store.retrieve(self.chat, ["开会"])
        self.assertEqual(self.store.reply_memory(self.chat, ["开会"], hits), ("", []))

    def test_paraphrased_cancellation_keeps_unrelated_hits_in_same_batch(self):
        self.update(["周六我们在图书馆碰个面吧。", "今晚做炒饭。"], pending=["双方约好周六在图书馆见面。"])
        self.update(["取消吧。"], resolved=[1])
        self.update(["天气晴朗。"], facts=["[近期] 天气晴朗。"])
        for rebuilt in (False, True):
            if rebuilt:
                # 同批重新整理时，模型可能只写当前话题。
                self.rebuild(["[近期] 天气晴朗。"], size=10)
            with self.subTest(rebuilt=rebuilt):
                hits = self.store.load(self.chat)["messages"][:2]
                summary, history = self.store.reply_memory(self.chat, ["图书馆"], hits)
                self.assertNotIn("图书馆", summary + "".join(history))
                self.assertIn("炒饭", "".join(history))

    def test_displaced_fact_can_be_corrected_by_its_prompt_number(self):
        self.update(["我喜欢喝红茶。"], facts=["[事实] 对方喜欢红茶。"])
        topics = [f"[近期] 话题{i} ".ljust(56, "甲") + "。" for i in range(22)]
        self.update(["别的话题。"], facts=topics)
        self.assertNotIn("红茶", self.store.get_summary(self.chat))
        self.store.append(self.chat, [("her", "现在改喝绿茶，不再喝红茶。")])

        def correct(*args, **kwargs):
            prompt = args[5][0].split("新增聊天记录")[0]
            match = re.search(r"(?m)^(\d+)\. - \[事实\] 对方喜欢红茶。$", prompt)
            self.assertIsNotNone(match)
            return json.dumps(dict(pending=[], resolved=[], obsolete=[int(match[1])],
                                   facts=["[事实] 对方改喝绿茶。"]))

        with patch("core.jev_client._api_key", return_value="offline"), \
                patch("core.llm.chat", side_effect=correct) as model:
            memory.ensure_summary(self.store, self.chat, provider="custom_openai", every=1)
        model.assert_called_once()
        summary, history = self.store.reply_memory(self.chat, ["红茶"], self.store.load(self.chat)["messages"][:1])
        self.assertIn("绿茶", summary)
        self.assertNotIn("红茶", summary + "".join(history))
        self.assertIn("已失效", memory_layers.describe(self.store.load(self.chat), "facts"))
        self.assertLessEqual(len(self.store.get_summary(self.chat)), memory.SUMMARY_MAX_CHARS)
        self.rebuild(["[事实] 对方改喝绿茶。"], size=10)
        hits = self.store.load(self.chat)["messages"][:1]
        self.assertEqual(self.store.reply_memory(self.chat, ["红茶"], hits), ("- [长期事实] 对方改喝绿茶。", []))

    def test_numbering_a_displaced_fact_does_not_change_an_unchanged_card(self):
        self.update(["我爱红茶。"], pending=["周末一起吃饭。"], facts=["[事实] 偏好红茶。"])
        self.update(["讨论计划。"], facts=[f"[近期] 话题{i} ".ljust(55, "甲") + "。" for i in range(24)])
        before = self.store.get_summary(self.chat)
        self.assertNotIn("红茶", before)
        self.store.append(self.chat, [("her", "红茶买哪种？")])
        with patch("core.jev_client._api_key", return_value="offline"), \
                patch("core.llm.chat", return_value='{"unchanged":true}') as model:
            memory.ensure_summary(self.store, self.chat, provider="custom_openai", every=1)
        prompt = model.call_args.args[5][0]
        self.assertIn("1. - [约定] 周末一起吃饭。", prompt)
        self.assertIn("- [事实] 偏好红茶。", prompt)
        self.assertEqual(self.store.get_summary(self.chat), before)

    def test_new_confirmation_after_cancellation_remains_active(self):
        event = "周末在图书馆见面。"
        self.update([event], pending=[event])
        self.update(["临时有事，先取消。"], resolved=[1])
        self.update(["重新约好了，" + event], pending=[event])
        self.rebuild(dict(pending=[event], resolved=[], facts=[]),
                     dict(pending=[], resolved=[1], facts=[]),
                     dict(pending=[event], resolved=[], facts=[]))
        hits = self.store.retrieve(self.chat, ["图书馆"])
        self.assertEqual(self.store.reply_memory(self.chat, ["图书馆"], hits), ("- [重要事件] " + event, []))

    def test_same_batch_facts_survive_display_limit_in_both_update_paths(self):
        tea = "[事实] 对方喜欢红茶。"
        topics = [f"[近期] 讨论第{i}项 ".ljust(56, "甲") + "。" for i in range(21)]
        self.update(["我喜欢红茶。"], facts=[tea, *topics])
        for rebuilt in (False, True):
            if rebuilt:
                self.rebuild([tea, *topics])
            with self.subTest(rebuilt=rebuilt):
                data = self.store.load(self.chat)
                self.assertNotIn("红茶", data["summary"]["text"])
                self.assertLessEqual(len(data["summary"]["text"]), memory.SUMMARY_MAX_CHARS)
                self.assertIn("红茶", self.store.reply_memory(self.chat, ["喝什么"])[0])
                self.assertEqual(data["summary"]["layers"]["facts"][0]["source_ids"], [1])

    def test_topic_changes_preserve_facts_and_events(self):
        tea, meeting = "我喜欢红茶。", "2032年3月8日在图书馆见面。"
        self.save(["- [事实] " + tea, "- [事件] " + meeting], tea, meeting)
        for i in range(35):
            layers = self.save(["- [事实] 我喜欢红茶", f"- [近期] 讨论接口版本{i}。"], f"接口版本{i}")
        self.assertEqual(len(layers["facts"]), 1)
        self.assertEqual(layers["facts"][0]["source_ids"], [1])
        self.assertEqual(layers["events"][0]["source_ids"], [2])
        self.assertEqual([row["text"] for row in layers["recent"]], ["讨论接口版本34。"])
        summary, _ = self.store.reply_memory(self.chat, ["图书馆在哪"], today=date(2032, 3, 8))
        self.assertIn(meeting, summary)
        self.assertNotIn("接口", summary)
        self.assertEqual(len(self.store.load(self.chat)["messages"]), 37)

    def test_expiry_and_cancellation_also_filter_original_hits(self):
        expired = "2029-03-08 交报告。"
        active = "2029-03-10 交报告。"
        self.save(["- [事件] " + expired, "- [事件] " + active], expired, active)
        hits = self.store.load(self.chat)["messages"]
        for today in (date(2029, 3, 9), date(2029, 3, 10)):
            summary, history = self.store.reply_memory(self.chat, ["报告"], hits, today=today)
            self.assertNotIn(expired, summary)
            self.assertIn(active, summary)
            self.assertFalse(history)
        layers = self.save(["- [事件] 已取消：" + active], "取消第二次交报告。")
        self.assertEqual(len(layers["events"]), 2)
        summary, history = self.store.reply_memory(self.chat, ["报告"], hits, today=date(2029, 3, 9))
        self.assertEqual((summary, history), ("", []))

    def test_topic_change_is_not_a_cancellation(self):
        self.save(["- [约定] 周六借书。"], "周六借书。")
        self.save(["- [近期] 讨论机器学习。"], "聊聊机器学习。")
        data = self.store.load(self.chat)
        summary, history = self.store.reply_memory(self.chat, ["借书"], data["messages"][:1])
        self.assertIn("借书", summary)
        self.assertFalse(history)
        self.assertIn("有效", memory_layers.describe(data, "events"))

    def test_cancel_after_topic_change_uses_one_bounded_update(self):
        self.save(["- [事件] 周六借书。"], "周六借书。")
        self.save(["- [近期] 讨论开发进度。"], "现在讨论开发进度。")
        self.store.append(self.chat, [("her", "周六借书的事取消吧。")])
        with patch.object(memory, "summarize_messages", return_value="- [事件] 已取消：周六借书。") as model:
            memory.ensure_summary(self.store, self.chat, provider="custom_openai", every=1)
        model.assert_called_once()
        self.assertIn("周六借书。", model.call_args.args[0])
        self.assertLessEqual(len(model.call_args.args[0]), memory.SUMMARY_MAX_CHARS)
        self.assertNotIn("借书", self.store.reply_memory(self.chat, ["借书"])[0])

    def test_last_cancelled_commitment_does_not_come_back_as_a_search_hit(self):
        self.save(["- [约定] 周六看展。"], "周六看展。")
        self.save(["- [事件] 已取消：周六看展。"], "取消看展。")
        hits = self.store.load(self.chat)["messages"][:1]
        self.assertEqual(self.store.reply_memory(self.chat, ["看展"], hits), ("", []))

    def test_large_input_is_projected_before_the_legacy_display_limit(self):
        lines = [f"- [近期] 项目讨论细节 {i}。" for i in range(150)]
        layers = self.save(lines + ["- [事实] 我不喝咖啡。"], "我不喝咖啡。")
        self.assertEqual(len(layers["recent"]), 8)
        self.assertEqual(layers["facts"][0]["text"], "我不喝咖啡。")

    def test_validated_delta_can_retire_old_facts_and_all_commitments(self):
        self.save(["- [约定] 周日借书。", "- [事实] 喜欢茶。"], "周日借书。", "喜欢茶。")
        self.store.append(self.chat, [("her", "取消吧，茶也不喝了。")])
        response = json.dumps(dict(pending=[], resolved=[1], facts=[], obsolete=[1]))
        with patch("core.jev_client._api_key", return_value="offline"), \
                patch("core.llm.chat", return_value=response):
            memory.ensure_summary(self.store, self.chat, provider="custom_openai", every=1)
        data = self.store.load(self.chat)
        self.assertEqual(data["summary"]["text"], "")
        self.assertIn("已结束", memory_layers.describe(data, "events"))
        self.assertIn("已失效", memory_layers.describe(data, "facts"))
        self.assertEqual(self.store.reply_memory(self.chat, ["周日借书"], data["messages"][:2]), ("", []))
        self.assertFalse(self.store.unsummarized(self.chat))

    def test_unchanged_topic_keeps_its_original_batch(self):
        self.save(["- [近期] 开发进展。"], "刚写完一个功能。")
        layers = self.save(["- [近期] 开发进展。"], "嗯。")
        self.assertEqual(layers["recent"][0]["source_ids"], [1])

    def test_rebuild_does_not_inherit_the_old_layers(self):
        self.save(["- [事实] 旧偏好。"], "旧偏好。")
        self.store.append(self.chat, [("her", "新话题。")])
        self.store.set_summary(self.chat, "- [近期] 新话题。", through_id=2, rebuild=True)
        data = self.store.load(self.chat)
        self.assertEqual(data["summary"]["layers"]["facts"], [])
        self.assertEqual(len(data["messages"]), 2)

    def test_query_and_history_share_a_whole_item_budget(self):
        lines = [f"- [事实] 偏好第{i}种字体。" for i in range(7)]
        self.save(["- [事实] 不喝咖啡。", *lines, "- [近期] 日程安排。"], "随便聊聊。")
        hits = self.store.append(self.chat, [("her", "咖啡豆")]) * 4
        for budget in (0, 1, 20, 64, 100):
            summary, history = self.store.reply_memory(self.chat, ["咖啡"], hits, budget=budget)
            self.assertLessEqual(len("\n".join(summary.splitlines() + history)), budget)
            self.assertNotIn("日程", summary)
            self.assertLessEqual(len(history), 1)
            if budget >= 20:
                self.assertTrue(summary.startswith("- [长期事实] 不喝咖啡。"))
                self.assertTrue(summary.endswith("。"))
        self.assertEqual(len(history), 1)

    def test_batch_sources_do_not_claim_exact_quotes(self):
        self.store.append(self.chat, [("her", x) for x in ["甲", "补录", "乙"]])
        self.store.set_summary(self.chat, "- [事实] 喜欢运动。", included_ids={1, 3})
        data = self.store.load(self.chat)
        row = data["summary"]["layers"]["facts"][0]
        self.assertEqual((row["source"], row["source_ids"]), ("batch", [1, 3]))
        self.assertIn("批次 #1、#3", memory_layers.describe(data, "facts"))
        self.assertEqual([m["id"] for m in self.store.unsummarized(self.chat)], [2])

    def test_read_only_migration_and_fallback(self):
        self.store.append(self.chat, [("her", "我喜欢红茶。")])
        original = self.store.load(self.chat)
        original["summary"] = {"text": "偏好：红茶。", "through_id": 1}
        path = Path(self.store._path(self.chat))
        path.write_text(json.dumps(original), encoding="utf8")
        before = path.read_bytes()
        self.assertIn("长期事实", self.store.reply_memory(self.chat, ["红茶"])[0])
        self.assertEqual(path.read_bytes(), before)
        with patch.object(memory_layers, "_build", side_effect=ValueError):
            self.assertEqual(self.store.reply_memory(self.chat, ["红茶"])[0], "偏好：红茶。")
            self.store.append(self.chat, [("her", "新消息")])
        self.assertEqual(self.store.get_summary(self.chat), original["summary"]["text"])
        self.assertNotIn("layers", self.store.load(self.chat)["summary"])
        self.store.append(self.chat, [("her", "又一条")])
        self.assertIn("layers", self.store.load(self.chat)["summary"])
        self.assertEqual(self.store.summarized_ids(self.chat), {1})

    def test_chat_isolation_reset_and_delete(self):
        self.save(["- [事实] 喜欢红茶。"], "喜欢红茶。")
        self.chat = "模拟乙"
        self.save(["- [事实] 喜欢绿茶。"], "喜欢绿茶。")
        other = self.store.load("模拟甲")["messages"]
        summary, history = self.store.reply_memory(self.chat, ["红茶"], other)
        self.assertNotIn("红茶", summary)
        self.assertFalse(history)
        self.store.reset_summary(self.chat)
        self.assertNotIn("layers", self.store.load(self.chat)["summary"])
        self.assertEqual(self.store.clear("模拟甲"), 1)
        self.assertEqual(self.store.reply_memory("模拟甲", ["红茶"]), ("", []))
        self.assertEqual(len(self.store.load(self.chat)["messages"]), 1)
        self.assertEqual(self.store.clear(), 1)
        self.assertEqual(list(Path(self.store.root).iterdir()), [])
