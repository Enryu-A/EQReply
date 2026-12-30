import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch
from benchmark import run,report


class EvalTests(unittest.TestCase):
    def test_cases(self):
        items=run.cases()
        self.assertEqual(len(items),100)
        self.assertEqual(len({json.dumps(x['messages']) for x in items}),100)
        self.assertEqual(list(Counter(x['scene'] for x in items).values()),[10]*10)
        for start in range(0,100,10):
            self.assertEqual(len({x['scene'] for x in items[start:start+10]}),10)

    def test_no_templates(self):
        with patch.object(run.fast,'generate',return_value={'local':[0,2],'candidates':['a','b','c']}) as call:
            row=run.run_one('test',run.cases()[0],'https://example.org')
            self.assertEqual(row['answers'],[None,'b',None])
            self.assertIsNone(call.call_args.kwargs['memory'])
            self.assertNotIn(run.cases()[0]['expect'],str(call.call_args))

    def test_fail_closed(self):
        with patch.object(run.fast,'generate',side_effect=ValueError('sensitive content')):
            r=run.run_one('test',run.cases()[0],'https://example.org')
            self.assertNotIn('sensitive',str(r))
            self.assertEqual(report.status(r),'请求失败')
            self.assertIsNone(report.metrics([r],4500)['mean'])

    def test_metrics(self):
        rows=[dict(ms=ms,error=None,answers=['a','b','c']) for ms in (1000,4500,5000,5001)]
        rows.append(dict(ms=200,error=None,answers=['a',None,'c']))
        rows.append(dict(ms=12000,error='timeout',answers=[None]*3))
        self.assertEqual(report.metrics(rows,4500),dict(n=6,full=4,by5=3,byBudget=2,errors=1,partial=1,mean=3875,p95=5001))

    def test_html_escape(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            data=dict(models=['a'],items=run.cases()[:1],budget_ms=4500,workers=1)
            (root/'manifest.json').write_text(json.dumps(data))
            result=dict(model='a',id='EQ001',ms=100,answers=['</script><script>','b','c'],error=None)
            (root/'results.jsonl').write_text(json.dumps(result))
            report.build(root)
            page=(root/'index.html').read_text(encoding='utf8')
            self.assertEqual(page.count('</script>'),1)
            self.assertNotIn('__DATA__',page)
            (root/'results.jsonl').write_text((json.dumps(result)+'\n')*2)
            with self.assertRaises(ValueError):
                report.build(root)
