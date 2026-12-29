"""Fixed Jev question set. Instructions/criteria in English; chat text stays Chinese."""

from __future__ import annotations

try:  # 当模块导入 / 当脚本直接跑 都能用
    from .persona import clean_persona
except ImportError:
    from persona import clean_persona

JUDGE_QUESTIONS: dict = {
    "literal_question": {
        "type": "noul",
        "instructions": (
            "Is the other person's latest message meant purely literally, with no subtext? "
            "Judge from the whole thread, not one sentence in isolation."
        ),
        "criteria": {
            "true": (
                "The latest message is a straightforward statement, question, or plan "
                "with no implied accusation, test, sarcasm, hint, or unsaid request."
            ),
            "false": (
                "There is subtext: a test of whether you remember or care, sarcasm, "
                "an implied complaint, a hint they will not say outright, a trap question, "
                "an accusation dressed as a question, or a cold/short line that really means blame."
            ),
        },
    },
    "is_banter": {
        "type": "noul",
        "instructions": (
            "Is the other person mainly playing around — joking, teasing, using a Chinese internet meme/梗, "
            "copy-pasta, self-deprecation, absurd exaggeration, or an obviously fake request (for example "
            "'v我50', '疯狂星期四', 'V我50', '给你一拳') — rather than making a literal request, a real "
            "complaint, or a loyalty test? Judge from the whole thread and the context note about "
            "who they are. Friendly "
            "sarcasm and fake demands count as banter. If they are genuinely upset or really asking you "
            "to do something, answer false."
        ),
        "criteria": {
            "true": (
                "The latest message is play: a joke, a meme/梗, teasing, sarcasm with no real hurt, "
                "self-mockery, absurd exaggeration, or a fake request whose whole point is the bit. "
                "A literal or earnest reply would kill the joke."
            ),
            "false": (
                "They mean it: a real plan, a real complaint, a real test of care, or serious logistics. "
                "If it could be a joke but the stakes are unclear, err on the serious side."
            ),
        },
    },
    "true_intent": {
        "type": "choice",
        "instructions": (
            "What is the other person's true intent in the latest message, given the full conversation? "
            "Prefer tone and context over surface wording. "
            "If they are checking whether you remember something or still care, choose confirm_you_care "
            "even if the words look like a request to 'say it' or to do something. "
            "If they already accepted and closed the matter peacefully, choose close_topic. "
            "Ending the relationship, deleting you, or 'don't talk to me' is vent_anger, never close_topic. "
            "Obvious memes, copy-pasta, fake demands (for example 'v我50' on Crazy Thursday / '疯狂星期四'), "
            "and playful 'you don't get it' teasing about a joke are casual_chat — NOT confirm_you_care "
            "and NOT request_action."
        ),
        "criteria": {
            "confirm_you_care": (
                "They are testing whether you remember, pay attention, or still care. "
                "Signals: 'did you forget again', 'then say it', 'you better', sarcastic 'busy person', "
                "asking you to prove you know a past conversation. "
                "If they mainly want a new deliverable or a yes on a time, do not use this. "
                "Do not use this for playful 'do you even get it' banter about a joke or meme."
            ),
            "vent_anger": (
                "They are angry or hurt and mainly want the feeling acknowledged. "
                "They are blaming or raising the temperature; a specific plan is not the main point yet."
            ),
            "request_action": (
                "They want a concrete action, time, deliverable, or commitment from you now, "
                "and this is a real ask, not a loyalty test."
            ),
            "seek_explanation": (
                "They want a factual explanation of why something happened. "
                "They asked why or what is going on, not mainly for an apology or a new plan."
            ),
            "casual_chat": (
                "Light talk, banter, sharing, teasing with a laugh, or friendly logistics "
                "with no emotional test and no conflict. A friend suggesting a meal time can be this "
                "if the thread is warm. Includes jokes, memes/梗, fake requests, playful "
                "self-deprecation, absurdity, and 'do you get it' teasing about a bit."
            ),
            "close_topic": (
                "Peaceful wrap-up only: they accepted an apology, confirmed a happy plan, said thanks, "
                "or clearly signaled they need nothing more. "
                "Not a breakup, not 'don't contact me', not sarcastic 'I'm used to it'."
            ),
        },
    },
    "danger_level": {
        "type": "score",
        "instructions": (
            "How close is this conversation to a fight or to hurting the relationship? "
            "Match the current scene. "
            "If they genuinely accepted an apology or confirmed a happy plan, score the cooled-down present, "
            "not an earlier complaint. "
            "If an ultimatum (break up, report to the boss, stop covering for you) is still in force "
            "and has not been withdrawn, stay in that high bin even if the latest line names a specific task."
        ),
        "criteria": [
            "Light chat or joking; no complaint, no test, no deadline.",
            "Mild tease or a small reminder that is easy to laugh off; a clumsy reply would only feel slightly awkward.",
            "A mild complaint or 'please remember next time' said without heat; they still send warm or practical follow-ups.",
            "Noticeable unhappiness; they mention being forgotten, ignored, or kept waiting, but still give you a chance to make it right.",
            "Sarcasm, cold short replies, or 'you better'; they are testing you, and a sloppy or fake-confident reply will escalate.",
            "Openly upset; they accuse you of not listening or not caring; they expect a real response, not a joke.",
            "Clearly angry and blaming you; a wrong reply will turn this into a fight.",
            "Last-chance warning. They will not cover for you, do not want to keep talking unless this changes, "
            "or tell you to finish a named checklist yourself because trust is almost gone.",
            "An ultimatum is already on the table even if they also give a practical next step: "
            "break up if you forget again, report you tonight, or stop working together if you miss this.",
            "Active rupture: they said it is over, told you not to reply, deleted you, or are exploding.",
        ],
    },
    "should_reply_now": {
        "type": "noul",
        "instructions": (
            "Should your next message contain substantive content? "
            "Substantive means: admitting a specific known fault, giving a concrete time/plan/deliverable, "
            "explaining facts you actually know, or reciting the recalled content they asked you to say. "
            "This is NOT 'should you send any message'. Timing is irrelevant. "
            "Answer FALSE if the thing they want you to recite or prove is not present in this snippet "
            "(you would be guessing). 'Then say it' / 'you better' while you are stalling is FALSE. "
            "Answer FALSE if they already accepted and closed the topic. "
            "Answer true only if the needed fact, plan, or named fault is already in this snippet."
        ),
        "criteria": {
            "true": (
                "The needed fact, named fault, or named time/place is already in this snippet, "
                "and they are waiting for that substance now."
            ),
            "false": (
                "Do not put substance in the next message: the recalled content is not in this snippet, "
                "they are testing whether you remember, a holding line is enough, "
                "saying less is safer, or they already closed the topic."
            ),
        },
    },
    "best_action": {
        "type": "choice",
        "instructions": (
            "What type of next action is best? Do not decide whether to send a message immediately. "
            "Ignore timing. Choose only the action type. "
            "If they asked you to recall a specific past message or event and you have not shown that you actually remember it, "
            "choose check_history — do not apologize or invent a plan instead. "
            "If they are playing/bantering — a joke, meme/梗, teasing, or a fake/absurd request — choose "
            "play_along, not a literal plan, apology, or serious acknowledgment. Never choose play_along "
            "in a real conflict or when they are genuinely upset. "
            "Ordinary requests and good news do not imply a need to challenge someone. "
            "Use push_back for a real boundary, correction or established mutual teasing. "
            "Choose push_back only when the relationship can take it and they are not genuinely hurt or upset."
        ),
        "criteria": {
            "check_history": (
                "Look up prior chat or facts before taking a position. "
                "Use when they ask you to repeat, recall, or prove you remember something specific."
            ),
            "apologize": (
                "Lead with a sincere apology for a real mistake or hurt already identified. "
                "Not for an unnamed forgotten thing when you should first find out what it was."
            ),
            "give_commitment": (
                "Give a concrete promise, deadline, or arrangement they asked for "
                "in a conflict or work-pressure setting."
            ),
            "explain": (
                "Explain what happened or why, without leading with apology or a new plan."
            ),
            "acknowledge": (
                "Show you heard them and care, without new facts, an apology, or a plan. "
                "Use for light chat or when they mainly need to feel seen."
            ),
            "say_less": (
                "Keep it short or add nothing. Extra words would over-explain, reopen a closed topic, "
                "or pour fuel on an ultimatum that told you not to talk."
            ),
            "make_plan": (
                "Propose or confirm logistics (time, place, task) for a non-conflict request "
                "such as a meal or a meeting."
            ),
            "play_along": (
                "Join the bit and return the joke with matching energy: exaggerate, deadpan, "
                "self-deprecate, tease back, extend the meme, or play along with the fake request. "
                "Do not fulfill it literally, explain the joke, or pull the tone back to serious. "
                "Use for memes/梗, banter, teasing, and fake or absurd requests; not for real "
                "conflict or real asks."
            ),
            "push_back": (
                "Push back with your own stance instead of agreeing: disagree, refuse, tease/roast, "
                "correct a wrong claim, challenge a bad idea, or give the opposite advice. "
                "Use for established banter, a needed correction or an "
                "unreasonable request — and the relationship can "
                "take it. Not for genuine hurt, anger, or serious conflict."
            ),
        },
    },
    "she_needs": {
        "type": "choice",
        "instructions": (
            "What does the other person need from you right now? Judge the LATEST message first. "
            "If they genuinely accepted (thanks / got it / 没事了 / 那就这样 / 收到了 / 过去了), "
            "you MUST choose nothing, even if earlier they wanted action or an apology. "
            "Sarcastic 'I'm used to it', 'whatever', 'I don't want to hear it', 'don't bother coming' "
            "is NOT genuine satisfaction — do not choose nothing. "
            "If they asked you to recap a named time/place/date, choose action. "
            "If they are testing whether you remember or still care, and the content is unnamed, choose care. "
            "If they are joking, teasing, or dropping a meme/梗 and want you to play along, choose play — "
            "not nothing, action, or care."
        ),
        "criteria": {
            "apology": (
                "They need a sincere apology for hurt or a mistake, and they have not accepted one yet."
            ),
            "action": (
                "They need a concrete action, time, commitment, recap of a named fact, or follow-through, "
                "and they have not yet accepted one."
            ),
            "explanation": (
                "They need a clear explanation of what happened or why, and have not received it."
            ),
            "care": (
                "They need proof you remember, listen, or care — a loyalty or attention test — "
                "not yet a plan or an apology. Sarcastic 'I am used to it' belongs here, not nothing."
            ),
            "play": (
                "They want you to catch and return the joke, match their energy, or play along with "
                "the bit; they are not asking for a real plan, explanation, apology, or serious "
                "reassurance."
            ),
            "nothing": (
                "They need nothing further. Genuine acceptance, a peaceful closed topic, or a rupture "
                "where they told you not to reply. Not sarcasm pretending to be fine, and not playful "
                "banter (which is play)."
            ),
        },
    },
    "tension_resolved": {
        "type": "noul",
        "instructions": (
            "Has interpersonal tension already been resolved? "
            "Answer true only if there was never tension, or the other person has clearly accepted, "
            "cooled down, joked again, or said it is fine. "
            "A sarcastic 'you better', an unanswered test, leftover blame, or an open ultimatum means false."
        ),
        "criteria": {
            "true": (
                "No remaining tension: they accepted, joked again, said it's fine, "
                "confirmed a happy plan, or the chat was never tense."
            ),
            "false": (
                "Tension is still present: they are waiting, testing, angry, sarcastic, "
                "issuing an ultimatum, or the issue is open."
            ),
        },
    },
}


# choice 类答案的中文说法，界面和起草小抄共用这一份（app/overlay.py 从这里导）。
CHOICE_LABELS: dict = {
    "true_intent": {
        "confirm_you_care": "希望确认你在意", "vent_anger": "表达不满或受伤",
        "request_action": "希望你采取行动", "seek_explanation": "希望了解原因",
        "casual_chat": "轻松交流", "close_topic": "平和结束话题",
    },
    "best_action": {
        "check_history": "先核对聊天记录", "apologize": "为已知问题道歉",
        "give_commitment": "给出具体承诺", "explain": "说明事实与原因",
        "acknowledge": "回应并表达理解", "say_less": "简短回应或留白",
        "make_plan": "商量具体安排", "play_along": "接梗/顺着玩",
        "push_back": "有态度地顶回去/拒绝",
    },
    "she_needs": {
        "apology": "真诚道歉", "action": "具体行动或安排", "explanation": "清楚的解释",
        "care": "关注与在意", "play": "接住梗/一起玩", "nothing": "可能无需补充回应",
    },
}

_GUIDE_FIELDS = (("true_intent", "对方意图"), ("she_needs", "对方需要"),
                 ("best_action", "建议动作"))


def guidance_text(answers: dict) -> str:
    """Jev 判断 → 喂给起草的中文小抄。只写有答案的那几项；没答案返回空串。"""
    lines = []
    for name, title in _GUIDE_FIELDS:
        choice = ((answers or {}).get(name) or {}).get("choice")
        label = CHOICE_LABELS[name].get(choice)
        if label:
            lines.append(f"- {title}：{label}（{choice}）")
    tail = []
    score = ((answers or {}).get("danger_level") or {}).get("score")
    if isinstance(score, (int, float)) and not isinstance(score, bool):
        tail.append(f"紧张度：{score:.0f}/9")
    noul = ((answers or {}).get("literal_question") or {}).get("noul")
    if isinstance(noul, (int, float)) and not isinstance(noul, bool):
        tail.append("字面意思：" + ("是" if noul >= 0.5 else "否（有潜台词）"))
    banter = ((answers or {}).get("is_banter") or {}).get("noul")
    if isinstance(banter, (int, float)) and not isinstance(banter, bool):
        tail.append("在玩梗/开玩笑：" + ("是" if banter >= 0.5 else "否"))
    if tail:
        lines.append("- " + "；".join(tail))
    if not lines:
        return ""
    return ("判断参考（Jev 给的；只决定这一句该做什么，口吻仍按我的，不必总顺着对方）：\n"
            + "\n".join(lines))


def build_state(messages: list, context_note: str = "", keep: int = 20,
                reply_to: str | None = None, persona: str | None = None,
                memory: dict | None = None) -> dict:
    """messages: (from, text) / (from, text, name) / dict（name 可选）。from 只认 her/me。

    name = 群里的发言人；有 name 就当群聊（chat.is_group）。reply_to = 群里指定的回复对象。
    context_note = 对象 / 场景备注，只作上下文，不决定语气（没有也不影响判断）。
    persona = 人设卡：Stage A（判断该做什么）不传，state 里就没有 chat.persona；
              Stage C（排序）传进来，state 里带 chat.persona（最多 6000 字，多了截断），
              Jev 才能按「像不像本人」排序。传空串也会带上 chat.persona=""。
    """
    cleaned = []
    for item in messages:
        if isinstance(item, dict):
            who, text, name = item.get("from"), item.get("text"), item.get("name")
        else:
            who, text = item[0], item[1]
            name = item[2] if len(item) > 2 else None
        if who not in ("her", "me"):
            raise ValueError(f"message from must be 'her' or 'me', got {who!r}")
        message = {"from": who, "text": str(text)}
        if name:
            message["name"] = str(name)
        cleaned.append(message)
    if keep and keep > 0:
        cleaned = cleaned[-keep:]
    latest_from = cleaned[-1]["from"] if cleaned else "her"
    chat = {
        "context_note": str(context_note or "").strip(),
        "messages": cleaned,
        "latest_from": latest_from,
        "is_group": any("name" in m for m in cleaned),
    }
    if reply_to:
        chat["reply_to"] = str(reply_to)
    if persona is not None:
        chat["persona"] = clean_persona(persona)  # 6000 字硬上限，超出截断
    if memory:
        if persona is not None and memory.get("voice"):
            chat["voice_hint"] = memory["voice"]
        summary = str(memory.get("summary") or "").strip()
        if summary:
            chat["memory_summary"] = summary[:1500]
        relevant = [str(x).strip() for x in (memory.get("relevant") or []) if str(x).strip()]
        if relevant:
            chat["relevant_history"] = relevant[:8]
    return {"chat": chat}


def build_rank_question(candidates: list[str]) -> dict:
    """Build the best_reply choice question. criteria values stay in original Chinese.

    排序同时看两件事：(a) 此刻合不合适（best_action / what they need / 最新一句的具体点），
    (b) 像不像 state.chat.persona 里的那个人、像不像对话里真实的 me（用词、句长、幽默、边界）。
    """
    if not 2 <= len(candidates) <= 3:
        raise ValueError("build_rank_question expects 2 or 3 candidate replies")
    keys = ("reply_a", "reply_b", "reply_c")[:len(candidates)]
    return {
        "best_reply": {
            "type": "choice",
            "instructions": (
                "Which candidate reply is the best next message? Rank by BOTH criteria together: "
                "(a) appropriate for this moment — it matches the best action type and what the other "
                "person actually needs, and it responds to the specific point in the latest message "
                "rather than a generic safe line; "
                "(b) sounds like me — it matches state.chat.persona, the user's own persona card "
                "(their wording, sentence length, punctuation habits, humor/banter style, boundaries, "
                "and what they say they would never say), AND it matches the real 'me' messages in "
                "state.chat.messages (how this person actually talks in this thread). "
                "Use state.chat.voice_hint when present as a soft guide to rhythm, never a required phrase. "
                "If state.chat.persona is empty, rely on the real 'me' messages and the thread. "
                "A candidate that is appropriate but sounds generic, AI-like, customer-service-like, "
                "over-polished, or out of character MUST be demoted, even if it is safe — it does not "
                "sound like the person. A candidate that sounds like the persona but is inappropriate "
                "for the moment (e.g. joking in a serious conflict) must also be demoted. "
                "If the thread is playful — memes/梗, teasing, jokes, or fake requests — prefer the "
                "candidate that actually catches and returns the joke with matching energy, and demote "
                "literal, earnest, or generic safe replies. "
                "Read consecutive fragments together. Prefer a direct answer or a small, specific reaction "
                "that matches how me normally replies in similar turns. A brief acknowledgement can be complete. "
                "Do not reward extra questions, forced disagreement, jokes or length for their own sake. "
                "Demote invented plans, actions, feelings, intimacy or memories, and replies that sound like "
                "a commentary on the conversation. "
                "Penalize dismissive, over-promising, off-topic, preachy/summarizing, or AI/formulaic "
                "replies; penalize cheap flattery and out-of-character jokes. "
                "If the facts are not yet confirmed, prefer the candidate that looks them up "
                "instead of faking memory or a vague apology."
            ),
            "criteria": {key: text for key, text in zip(keys, candidates)},
        }
    }
