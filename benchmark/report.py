"""Offline metrics and standalone review sheet. No network or extra judge requests."""
import argparse
import json
import math
import random
import statistics
from pathlib import Path

ROOT=Path(__file__).resolve().parent


def status(row):
    if row['error']:
        return '请求失败'
    if not all(row['answers']):
        return '缺档或无有效内容'
    return '5 秒内完整' if row['ms']<=5000 else '完整但迟到'


def metrics(rows,budget):
    full=[r['ms'] for r in rows if all(r['answers']) and not r['error']]
    full.sort()
    return dict(n=len(rows),full=len(full),by5=sum(t<=5000 for t in full),
                byBudget=sum(t<=budget for t in full),errors=sum(bool(r['error']) for r in rows),
                partial=sum(not r['error'] and not all(r['answers']) for r in rows),
                mean=round(statistics.mean(full)) if full else None,
                p95=full[math.ceil(len(full)*.95)-1] if full else None)


def build(folder):
    data=json.loads((folder/'manifest.json').read_bytes())
    rows=[json.loads(s) for s in (folder/'results.jsonl').read_text(encoding='utf8').splitlines() if s]
    items={c['id']:c for c in data['items']}
    observations=folder/'observations.json'
    notes=json.loads(observations.read_bytes()) if observations.exists() else {}
    pairs=set()
    for row in rows:
        pair=(row['model'],row['id'])
        if pair in pairs or pair[0] not in data['models'] or pair[1] not in items or len(row['answers'])!=3:
            raise ValueError(f'Unexpected result: {pair}')
        pairs.add(pair)
        row['status']=status(row)
        row['observation']=notes.get(row['model'],{}).get(row['id'],'')
    stats=[dict(model=m,**metrics([r for r in rows if r['model']==m],data['budget_ms'])) for m in data['models']]
    stats.sort(key=lambda s:(-s['by5']/max(1,s['n']),-s['full'],s['mean'] or 1e9))
    (folder/'summary.json').write_text(json.dumps(stats,indent=2,ensure_ascii=False),encoding='utf8')
    rng=random.Random(120)
    rng.shuffle(rows)
    for row in rows:
        row['order']=rng.sample(range(3),3)
    data.update(rows=rows,stats=stats)
    payload=json.dumps(data,ensure_ascii=False).replace('<',r'\u003c').replace('>',r'\u003e').replace('&',r'\u0026')
    page=(ROOT/'report.html').read_text(encoding='utf-8-sig').replace('__DATA__',payload)
    (folder/'index.html').write_text(page,encoding='utf8')
    for s in stats:
        print(s)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('name',nargs='?',default='pilot')
    folder=(ROOT/'reports'/parser.parse_args().name).resolve()
    if folder.parent!=(ROOT/'reports').resolve():
        parser.error('Use a run name')
    build(folder)
