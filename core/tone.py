"""Short local cues for the current turn. Never insert raw chat into system prompts."""
import re
from . import guard

HINTS = {
    "boundary": "对方在索取信息或试探边界。沿用我明确说过的限制，不替我授权、泄露或承诺。",
    "conflict": "可能是委屈或反话，回应具体不满，不抬杠，也别凭空认错或揣测动机。",
    "share": "对方在分享小事或自嘲，接住有趣的细节就够了，别当成求助，也别嘲笑对方。",
    "risk": "有险情，先确认已知安全状况。对方已说没出门就别再问是否脱险，别顺着自嘲开玩笑。",
    "listen": "对方只想倾诉，接住具体委屈，不分析、不提建议、不追问。",
    "space": "对方明确想静一静，简短尊重边界，不追问，不催回。",
    "close": "对方在收尾，顺势结束，一句就够，别再开新话题。",
    "thanks": "轻轻接下谢意，不邀功，不追加请求。",
    "banter": "把发财当近况寒暄，可轻微自嘲。没提过的工作、城市和收入都别编。",
    "news": "接住好消息里最具体的一点，替对方高兴，不抢话，不索要请客。",
    "vent": "先回应对方为什么累或烦，不讲大道理，不急着替人解决。",
    "work": "先回应明确的问题，区分已知和待确认，别擅自承诺时间或进度。",
    "invite": "抓住尚未确定的安排，已说过的时间地点不要再问，别替我做决定。",
    "casual": "按最后一轮的真实意图接话。信息够用就直接回应，不拿反问当结尾。",
}
LOCAL = {
    "boundary": ("这个不太方便，换个办法吧", "这个不方便", "不行"),
    "conflict": ("我想听听你怎么想的", "我听到了", "嗯"),
    "share": ("这也太有画面了", "还真是", "哦"),
    "listen": ("你说，我听着呢", "嗯，你说", "听着呢"),
    "space": ("好，你先歇会儿，不用急着回", "好，先不聊了", "行"),
    "close": ("好，回头再聊", "回聊", "嗯"),
    "thanks": ("别客气啦", "不客气", "嗯"),
    "banter": ("发财还得靠你带带我", "哪有发财", "就那样"),
    "news": ("真替你高兴，这下能好好庆祝了", "恭喜啊", "挺好"),
    "vent": ("光听着都觉得累，辛苦了", "确实挺累的", "嗯"),
}


def scene(messages, target, keep, ctx):
    last = ctx["latest"]
    if re.search("先别打电话|先别联系|别再问了",last):
        return "space"
    if ctx["risk"]:
        return "risk"
    rows = guard.focus(messages, target)
    incoming = []
    for row in reversed(rows[-keep:] if keep > 0 else rows):
        if row[0] == "me":
            break
        if row[0] == "her" and (not target or (len(row)>2 and row[2]==target)):
            incoming.append(str(row[1]))
            if len(incoming)==4:
                break
    turn = " ".join(reversed(incoming))
    if re.search(r"想静静|想一个人待|别再问|先别打扰|暂时不想聊",last):
        return "space"
    if re.search(r"^(?:好[的吧啦呀]?[,， ]*)?(?:晚安|先睡了|我睡了|我先睡了|回聊|改天聊|先不聊了|先忙了|我先忙了)[哈啦啊哦呀~！!。 ]*$",last):
        return "close"
    if re.search(r"只想.{0,4}(?:说说|吐槽)|就想.{0,4}吐槽|不用.{0,4}建议|别.{0,3}讲道理|听我说就好|不想听|不用.*教我|只是想.*分享",turn):
        return "listen"
    if re.fullmatch(r"(?:好[的嘞]?[,， ]*)?(?:谢谢|多谢|谢啦|谢了|辛苦了)[你您啦哈啊呀哦~！!。 ]*",last):
        return "thanks"
    if re.search(r"验证码.{0,5}(?:发|给)|(?:发|给).{0,5}验证码|私人微信|客户名单|同事手机号|用你的账号",turn):
        return "boundary"
    if re.search(r"不方便(?:给|透露)|不想把.{0,8}发|不喝酒|不直接给答案|只在这里聊",ctx["mine"][-70:]) and re.search(r"总行|也行|几位数|给我|一杯|加个",last):
        return "boundary"
    if re.search(r"你根本|你至少|你老是|一点也不觉得好笑|原来你还知道|消息.{0,5}难回|我还参与干嘛|你怎么又|你每次都",last):
        return "conflict"
    if guard.WORK.search(last) or guard.EQUIP.search(last) or re.search("拍板|参会|优先级|脱敏|文字更新|发截图",last):
        return "work"
    if guard.INVITE.search(last) or re.search("去.{1,6}不[?？]?$|要不要去|约不约",last):
        return "invite"
    if re.search(r"哪.{0,5}发财|最近.{0,4}发财",last):
        return "banter"
    if re.search(r"好累|累死|累坏|累瘫|好烦|烦死|难受|委屈|崩溃|心累|被骂|不甘心|丢人|尴尬|被当众批评|不敢回|失落|沮丧",turn):
        return "vent"
    if re.search(r"上岸了|拿到.{0,5}offer|我升职了|我考上了|我过了面试|我被录取了",last,re.I) and not re.search(r"没|不|如果|要是|[?？]|吗",last):
        return "news"
    if re.search(r"哈哈|笑死|笑不活|破防了|灵魂.{0,4}路上|奖励自己|给我鼓掌|最好吃的|准确说是",last):
        return "share"
    return "casual"


def options(kind, ctx):
    last = ctx["latest"]
    if kind == "conflict":
        if "不好笑" in last or "不觉得好笑" in last:
            return ("对不起，拿你开玩笑过头了", "抱歉，这玩笑不合适", "知道了")
        if "报平安" in last or "难回" in last:
            return ("抱歉啊，让你等了", "抱歉，回晚了", "嗯，回了")
        if "问我" in last or "参与" in last:
            return ("确实该先听听你的意见，你说", "你怎么看这事", "你说吧")
    if kind == "boundary" and "验证码" in ctx["turn"]:
        return ("验证码不能给，你是卡在哪一步了", "验证码不方便发", "不给")
    if kind == "boundary" and "不喝酒" in ctx["mine"] and "一杯" in last:
        return ("真不喝了，我拿饮料陪你吧", "我不喝酒", "不喝")
    if kind == "space" and "先别打电话" in ctx["latest"]:
        return ("好，先不打扰你了，想聊了再找我", "好，先不打电话", "知道了")
    if kind == "close" and re.search("睡|晚安",ctx["latest"]):
        return ("晚安，睡个好觉", "晚安啦", "嗯")
    if kind == "vent" and not re.search("累",ctx["latest"]):
        return ("碰上这种事确实不好受", "挺闹心的", "嗯")
    return LOCAL.get(kind)


def issue(text, kind, previous):
    if re.search(r"作为(?:一个|一名)?(?:AI|人工智能)|感谢您的反馈|希望以上.{0,6}帮助|很高兴为您服务|如有任何疑问|建议您可以尝试|我完全理解你(?:的感受|现在的心情)", text, re.I):
        return "套话"
    if kind == "space" and re.search(r"我给你打|我打给你|接一下电话|我现在打",text):
        return "违背联系意愿"
    if kind in ("listen","space","close") and re.search(r"[?？]|(?:吗|么|怎么样|怎么了|咋了|说说看)[呀呢啊。]*$",text):
        return "不合时宜的追问"
    if kind in ("listen","space") and re.search(r"你应该|你可以试|建议你|不如你|你得学会|你要学会",text):
        return "违背倾诉意愿"
    def stem(s):
        return re.sub(r"[呀啊啦呢哦吧哈哇嘛哟噢]+$", "", re.sub(r"[\s，,。.!！?？~～…]+","",s))
    key = stem(text)
    if len(key)>=2 and any(stem(s)==key for s in previous):
        return "仅语气词不同"
    return ""
