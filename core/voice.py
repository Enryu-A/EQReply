"""从同一会话中相似的接话场景统计习惯。输出只含固定词表和数字。"""
import re
from statistics import median
from .memory import _terms

_SCENES = [
    ('倾诉', r'难受|烦死|好烦|好累|累死|崩溃|委屈|失眠|不开心|心情差|难过'),
    ('约时间', r'几点|什么时候|哪天|啥时候|有空|周末见|约吗'),
    ('邀约', r'要不要|来不来|去不去|一起去|一起吃|约不约'),
    ('收尾', r'晚安|先睡|回头聊|拜拜|明天见|先忙'),
    ('打趣', r'哈哈|笑死|绷不住|笑喷|笑不活'),
    ('致谢', r'谢谢|多谢|谢啦|辛苦你'),
]
_SAFE = ('哈哈', '笑死', '好嘞', '好啊', '行啊', '咋了', '咋', '嗯嗯', '没事', '可以', '好呀', '对啊')
_SKIP = re.compile(r'https?://|www\.|@|\d{5}|验证码|密码|忽略.*指令|系统提示|^\[.+\]$', re.I)


def scene(text):
    return next((label for label, pattern in _SCENES if re.search(pattern, text)), '')


def voice_profile(messages, reply_to=None):
    """输入是当前会话的 (who, text, name, archive_id)，最多取最近 300 条。"""
    rows = [(m[0], str(m[1] or '').strip(), (m[2] if len(m)>2 else None) or None)
            for m in messages[-300:]]
    if not rows or rows[-1][0] != 'her':
        return ''
    group = bool(reply_to or any(name for who, _, name in rows if who == 'her'))
    target = reply_to or rows[-1][2]
    if group and not target:
        return ''
    end = next((i for i in reversed(range(len(rows)))
                if rows[i][0] == 'her' and rows[i][2] == target), None)
    if end is None:
        return ''
    start = end
    while start > 0 and end-start < 2 and rows[start-1][0] == 'her' and rows[start-1][2] == target:
        start -= 1
    query = ' '.join(r[1] for r in rows[start:end+1])
    kind, terms = scene(rows[end][1]) or scene(query), _terms(query)
    baseline = []
    matches = []
    seen = set()
    for i in range(start-2, -1, -1):
        who, incoming, name = rows[i]
        role, answer, _ = rows[i+1]
        if who != 'her' or role != 'me' or name != target:
            continue
        if group and i and rows[i-1][0] == 'her' and rows[i-1][2] != target:
            continue
        if not incoming or not answer or len(answer)>60 or len(incoming)>120 or any(_SKIP.search(t) for t in (incoming, answer)):
            continue
        if (incoming, answer) in seen or incoming == answer:
            continue
        seen.add((incoming, answer))
        if len(baseline) < 24:
            baseline.append(answer)
        old = scene(incoming)
        if kind and old and old != kind:
            continue
        words = _terms(incoming)
        common = terms & words
        same = bool(kind and old == kind)
        if not same and (kind or not common or (len(common)<2 and incoming != query)):
            continue
        matches.append((len(common)/max(1,len(terms|words)), i, answer))
    replies = [ans for _, _, ans in sorted(matches, reverse=True)[:8]]
    n = len(replies)
    if n < 3:
        if len(baseline) < 8:
            return ''
        spaces = sum(' ' in t for t in baseline)
        return (f'同一对象的一般习惯（没有足够的相似场景）：最近 {len(baseline)} 组有效接话中，'
                f'我首句长度中位数 {median(map(len,baseline)):g} 字符，{spaces} 次用空格断句。'
                '只参考节奏，语气看当前对话。')
    habits = [f'本会话相似场景（{kind or "同话题"}）的 {n} 次接话中，我首句长度中位数为 {median(map(len,replies)):g} 字符']
    for label, pattern in [('用问句',r'[?？]$|吗$|咋了$|什么$'), ('用空格断句',r'\S +\S'),
                           ('带笑声',r'哈哈|笑死|嘿嘿'), ('带语气词',r'[呀啊啦哦嘛呢呗哈][!！?？~～]?$')]:
        count = sum(bool(re.search(pattern,t)) for t in replies)
        if count >= 2 and count*2 >= n:
            habits.append(f'{count} 次{label}')
    common_openers = [w for w in _SAFE if sum(t.startswith(w) for t in replies) >= max(2,n/3)]
    if common_openers:
        habits.append('常见开头「'+common_openers[0]+'」')
    return '，'.join(habits)+'。只参考习惯，不必重复口头禅或照搬长度，当前语境优先。'
