"""Integration test for the standalone local report, using Qt offscreen."""
import os
import sys
from pathlib import Path

os.environ['QT_QPA_PLATFORM']='offscreen'
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer,QUrl
from PySide6.QtWebEngineWidgets import QWebEngineView

app=QApplication([])
view=QWebEngineView()
test="""(()=>{
 if(document.querySelectorAll('tbody tr').length!==5) return 'table';
 if(document.querySelectorAll('.card').length!==3) return 'cards';
 const el=id=>document.getElementById(id);
 if(!el('blind').checked||!el('model').disabled) return 'blind';
 el('vote').value='B';el('vote').dispatchEvent(new Event('input'));
 el('d2').value=el('d2').options[1].value;el('d2').dispatchEvent(new Event('input'));
 el('next').click();el('prev').click();
 if(el('vote').value!=='B'||el('d2').selectedIndex!==1) return 'review';
 el('blind').click();
 if(el('model').disabled||el('vote').value!=='B') return 'reveal';
 el('filter').selectedIndex=1;el('filter').dispatchEvent(new Event('change'));
 el('model').selectedIndex=1;el('model').dispatchEvent(new Event('change'));
 if(!el('badge').textContent.includes(el('model').value)) return 'filter';
 return 'ok'
})()"""
def result(value):
    print('UI:',value)
    app.exit(0 if value=='ok' else 1)
def loaded(ok):
    if not ok:
        return app.exit(1)
    view.page().runJavaScript(test,result)
view.loadFinished.connect(loaded)
view.load(QUrl.fromLocalFile(str(Path(sys.argv[1]).resolve())))
QTimer.singleShot(15000,lambda:app.exit(2))
sys.exit(app.exec())
