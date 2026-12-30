"""Re-run local checks on frozen model outputs without calling providers."""
import json
from collections import Counter
from html import escape
from pathlib import Path

from core import fast


def replay(folder):
    manifest=json.loads((folder/'manifest.json').read_bytes())
    tasks={c['id']:c for c in manifest['items']}
    counts=Counter()
    changes=[]
    samples=[]
    pairs=set()
    for line in (folder/'results.jsonl').read_text(encoding='utf8').splitlines():
        row=json.loads(line)
        pair=(row['id'],row['model'])
        if pair in pairs:
            raise ValueError('Duplicate result')
        pairs.add(pair)
        if not any(row['answers']):
            continue
        c=tasks[row['id']]
        result=fast.finish(c['messages'],c['target'],json.dumps(row['answers'],ensure_ascii=False))
        if len(set(result['candidates']))!=3:
            raise ValueError('Repeated candidate after local check')
        samples.append((row,result))
        if not result['local']:
            continue
        lines=[]
        for i,after in enumerate(result['candidates']):
            before=row['answers'][i] or '原始档位缺失'
            reason=result['rejected'].get(i,'缺档或重复') if i in result['local'] else ''
            if reason:
                counts[reason]+=1
            cols=[fast.NAMES[i],before,reason or '保留',after]
            cells=''.join('<td>'+escape(x)+'</td>' for x in cols)
            lines.append('<tr class="'+('changed' if reason else '')+'">'+cells+'</tr>')
        history='　'.join((name or ('我' if role=='me' else '对方'))+'：'+text for role,text,name in c['messages'])
        heading=' · '.join(filter(None,[c['id'],c['scene'],row['model'],('回复给 '+c['target']) if c['target'] else '']))
        changes.append('<section><h2>'+escape(heading)+'</h2><p>'+escape(history)+'</p><table>'
                       '<tr><th>档位</th><th>原模型输出</th><th>检查结果</th><th>检查后显示</th></tr>'+
                       ''.join(lines)+'</table></section>')
    page="""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>高情商回复 1.2.1 · 离线对照</title>
    <style>body{font:15px/1.7 'Microsoft YaHei UI',sans-serif;background:#f3f6f3;color:#19382b;max-width:1020px;margin:36px auto;padding:0 16px}
    section{background:white;border-radius:16px;padding:16px 22px;margin:16px 0;overflow:auto}
    h2{font-size:17px;color:#087644}p{color:#546c60}table{width:100%;min-width:620px;border-collapse:collapse;text-align:left}
    th,td{padding:10px;border-bottom:1px solid #e3eee6}td:first-child,td:nth-child(3){white-space:nowrap}
    .changed{background:#edf9ef}.changed td:nth-child(3){color:#9b461d}td:nth-child(2),td:last-child{width:36%}</style>
    <h1>回复检查 · 离线回放</h1>"""
    page+=f'<b>{len(pairs)} 次历史请求　{len(samples)} 组有原文　{len(changes)} 组有调整　{sum(counts.values())} 条本地补位</b>'
    page+='<p>仅展示有调整的组。绿色行表示本地模板替换，不是新模型输出。原因是规则命中，不能当作人工判定。没有模型原文的请求不纳入质量比较。本次没有重新测试网络速度与新提示词。</p>'
    (folder/'replay.html').write_text(page+''.join(changes)+'</html>',encoding='utf8')
    print(len(pairs),len(samples),len(changes),sum(counts.values()),dict(counts))
    return samples


if __name__=='__main__':
    replay(Path(__file__).resolve().parent/'reports'/'pilot')
