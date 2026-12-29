# -*- coding: utf-8 -*-
"""端到端冒烟：用示例对话跑一遍完整链，打印判断 + 排好序的候选。

链路是三段式：Jev 判断（8 道题，不看人设） → 带着人设和判断起草 3 条 → Jev 带着人设排序，两次 Jev 调用。
v2 的声音由 PERSONA（人设卡）+ 真实聊天样本决定；CONTEXT_NOTE 只是对象/场景备注，不决定语气。

全程只要两把 key：判断一把 JEV_API_KEY（OpenRouter 或 TypeSafe 的），起草一把 LLM_API_KEY。

    set JEV_API_KEY=...   &  set LLM_API_KEY=...    (Windows)
    export JEV_API_KEY=... && export LLM_API_KEY=...(mac/Linux)
    python tools/demo.py
    python tools/demo.py --dry-run   # 不联网、不要 key：只打印将要发给起草模型的 system/user 提示词

默认：判断走 OpenRouter，起草走 DeepSeek 官网直连。换别家改下面两个常量
（可选的来源见 core/providers.py 的两张表）。
"""
from __future__ import annotations

import argparse
import io
import os
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # 直接 python tools/demo.py 也能找到 core/

from core.engine import analyze
from core.jev_client import JevError
from core.persona import build_draft_system, build_draft_user
from core.questions import guidance_text

MESSAGES = [
    ("her", "你今天是不是又忘了我跟你说过什么？"),
    ("me", "记得，你先别提示我，让我自己说。"),
    ("her", "那你说。"),
    ("me", "等一下，我想说完整一点。"),
    ("her", "你最好是。"),
]
# 人设卡示例（真实使用时换成你自己写的人设；模板见 docs/persona-template.md）
PERSONA = """## 我是谁
25 岁，做后端的，平时话不多，熟了以后爱损人。

## 我平时怎么说话
短句，基本不用句号；常用「行」「可以」「笑死」；偶尔用 😋；不客套。

## 我的幽默和接梗方式
冷幽默、自嘲、互损；别人吹牛我就顺着捧两句再拆台。

## 认真或冲突的时候
不玩梗，先说事实，再给具体安排；不写小作文，不逃避。

## 我绝不会说的话
「理解你的感受」「建议你」「亲」「加油哦」这类客服/AI 腔，也不说「首先/其次/总之」。
"""
CONTEXT_NOTE = "对方是我女朋友，最近在跟我闹别扭，嘴上说没事其实在等我哄"
PROVIDER = "deepseek"        # 起草来源，见 core.providers.DRAFT_PROVIDERS
JEV_PROVIDER = "openrouter"  # 判断来源：openrouter 或 typesafe


def fmt(name: str, ans: dict) -> str:
    t = ans.get("type")
    if t == "noul":
        return f"{name}: {ans.get('noul'):.2f}"
    if t == "choice":
        return f"{name}: {ans.get('choice')} (conf {ans.get('confidence'):.2f})"
    if t == "score":
        return f"{name}: {ans.get('score'):.1f}/9 (conf {ans.get('confidence'):.2f})"
    return f"{name}: {ans}"


def dry_run() -> int:
    """只拼提示词、不调任何 API：看人设卡是否排在规则前面、20 条上下文/真实语料/最新标记长什么样。"""
    print("=== 人设卡（PERSONA） ===")
    print(PERSONA)
    print("\n=== 对象 / 场景备注（CONTEXT_NOTE，只作上下文，不决定语气） ===")
    print(CONTEXT_NOTE)
    print("\n=== 起草 system prompt（人设卡在前，固定声音/安全/输出规则在后） ===")
    print(build_draft_system(PERSONA))
    print("\n=== 起草 user prompt（对话 + 真实样本/回复对 + 生成要求） ===")
    print(build_draft_user(MESSAGES, context_note=CONTEXT_NOTE, keep=20,
                           guidance=guidance_text({})))
    print("\n（--dry-run：没调 Jev / 起草模型，也没读 key。）")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="高情商回复 端到端冒烟")
    parser.add_argument("--dry-run", action="store_true",
                        help="不联网：只打印起草用的 system/user 提示词后退出")
    args = parser.parse_args(argv)
    if args.dry_run:
        return dry_run()

    print("对话:")
    for w, t in MESSAGES:
        print(f"  {w}: {t}")
    print(f"场景备注: {CONTEXT_NOTE}")
    try:
        r = analyze(MESSAGES, PERSONA, context_note=CONTEXT_NOTE,
                    provider=PROVIDER, jev_provider=JEV_PROVIDER)
    except JevError as e:
        print(f"\n失败: {e}")
        return 1

    print("\n判断:")
    for name in ("literal_question", "is_banter", "true_intent", "danger_level",
                 "should_reply_now", "best_action", "she_needs", "tension_resolved"):
        if name in r["answers"]:
            print("  " + fmt(name, r["answers"][name]))

    block = guidance_text(r["answers"])  # 起草时喂进去的那张小抄
    if block:
        print("\n" + block)

    print("\n候选（Jev 排序，★ = 推荐）:")
    from core.rubric import LABELS
    for i, c in enumerate(r["candidates"]):
        tag = LABELS[r["levels"][i]]
        print(f"  {'★' if i == r['best_index'] else ' '} [{tag}] {c}")

    u = r["usage"]
    if u:
        print(f"\nusage: in={u.get('input_tokens')} out={u.get('output_tokens')} "
              f"cost=${u.get('cost')}")
    print("\n期望核对: true_intent≈confirm_you_care, best_action≈check_history, danger_level 中高档")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
