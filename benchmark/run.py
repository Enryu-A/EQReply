"""Use the installed desktop generation path with synthetic inputs only."""
import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import time
from pathlib import Path
from urllib.parse import urlsplit

from core import fast
from core.providers import LLM_ENV

ROOT = Path(__file__).resolve().parent
MODELS = ['Qwen3.8-Flash-Next','DeepSeek-V4.1-Flash','GLM-5.3-Flash','MiMo-V2.6-Flash','Gemma-4-31B-IT']
PERSONA = '我平时用简短自然的中文，熟人可以玩笑，工作沟通直接有礼，不编造事实。'


def cases():
    items = []
    for n, line in enumerate((ROOT/'cases.txt').read_text(encoding='utf-8-sig').splitlines(),1):
        scene, note, turns, expect, *target = line.split('|')
        messages = []
        for turn in turns.split('/'):
            name, text = turn.split(':',1)
            if not text.strip() or not name or (not target and name not in ('我','对')):
                raise ValueError(f'Invalid turn {n}')
            messages.append(['me' if name=='我' else 'her', text, name if target and name!='我' else None])
        if messages[-1][0]!='her' or (target and target[0] not in [m[2] for m in messages]):
            raise ValueError(f'Invalid target {n}')
        items.append(dict(id=f'EQ{n:03}',scene=scene,note=note,messages=messages,
                          expect=expect,target=target[0] if target else None))
    return items


def configure():
    import winreg
    cfg=json.loads((ROOT.parents[1]/'app/config.json').read_bytes())
    base=cfg['draft_base_url'].rstrip('/')
    url=urlsplit(base)
    if cfg['draft_provider']!='custom_openai' or base!='https://developer.amd.com.cn/radeon/api/v1' or url.username:
        raise ValueError('Only the configured AMD endpoint is supported')
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER,'Environment') as k:
        key=winreg.QueryValueEx(k,LLM_ENV)[0].strip()
    if not key:
        raise ValueError('Missing saved draft key')
    os.environ[LLM_ENV]=key
    return base


def run_one(model,item,base):
    start=time.perf_counter()
    try:
        r=fast.generate(item['messages'],PERSONA,provider='custom_openai',model=model,
                        base_url=base,keep=20,note=item['note'],target=item['target'],
                        memory=None,timeout=12)
        local=r['local']
        answers=[text if i not in local else None for i,text in enumerate(r['candidates'])]
        error=None
    except Exception as exc:
        error=type(exc).__name__+' '+str(getattr(exc,'status',None) or '')
        answers=[None]*3
    ms=round((time.perf_counter()-start)*1000)
    return dict(model=model,id=item['id'],ms=ms,answers=answers,error=error)


def run(limit,folder,workers):
    sample=cases()[:limit]
    if len(sample)!=limit or not 1<=limit<=100:
        raise ValueError('Invalid sample size')
    base=configure()
    folder.mkdir(parents=True,exist_ok=False)
    info=dict(version='1.2',models=MODELS,items=sample,persona=PERSONA,workers=workers,
              budget_ms=round(fast.BUDGET*1000),engine=hashlib.sha256(Path(fast.__file__).read_bytes()).hexdigest())
    (folder/'manifest.json').write_text(json.dumps(info,ensure_ascii=False,indent=2),encoding='utf8')
    jobs=[]
    for i,item in enumerate(sample):
        offset=i%len(MODELS)
        jobs.extend((model,item) for model in MODELS[offset:]+MODELS[:offset])
    from core.llm import _fast_client
    _fast_client(base,os.environ[LLM_ENV],(),12)  # construct local SDK, no network request
    with (folder/'results.jsonl').open('x',encoding='utf8') as out, concurrent.futures.ThreadPoolExecutor(workers) as pool:
        pending={pool.submit(run_one,m,it,base) for m,it in jobs}
        for i,future in enumerate(concurrent.futures.as_completed(pending),1):
            row=future.result()
            out.write(json.dumps(row,ensure_ascii=False)+'\n')
            out.flush()
            print(i,row['model'],row['id'],row['ms'],sum(bool(a) for a in row['answers']),row['error'],flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--live',action='store_true')
    parser.add_argument('--count',type=int,default=10)
    parser.add_argument('--workers',type=int,choices=[1,2],default=1)
    parser.add_argument('--name',default='pilot')
    args=parser.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9_-]+',args.name):
        parser.error('Invalid run name')
    if args.live:
        run(args.count,ROOT/'reports'/args.name,args.workers)
    else:
        print('Offline:',len(cases()),'cases. No requests sent.')
