"""Run in a disposable Python process from the project root."""
from pathlib import Path
import os,sys,tempfile
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
def main():
    os.chdir(ROOT)
    for k in list(os.environ):
        if k.startswith('CASELEAF_') or k=='DATABASE_URL':os.environ.pop(k)
    with tempfile.TemporaryDirectory(prefix='caseleaf-check-') as td:
        db=Path(td)/'check.sqlite'
        os.environ.update(CASELEAF_DB=str(db),CASELEAF_PRODUCT_POLISH='1',CASELEAF_MODEL='')
        import app
        from fastapi.testclient import TestClient
        from privacy import exercise
        from answers import check
        if Path(app.engine.url.database).resolve()!=db.resolve():raise RuntimeError('Unexpected database')
        try:
            with TestClient(app.app) as client:
                for path in ('/','/ui.js','/style.css','/product/product.css','/product/assistant_focus.css','/product/polish.css','/api/health','/api/cases'):
                    client.get(path).raise_for_status()
                def send(mode):
                    def ask(q,session,prev):
                        return client.post('/api/CL-1042/assistant',json=dict(mode=mode,question=q,conversation=session,previous_turn=prev)).raise_for_status().json()
                    return ask
                privacy=exercise(send('retrieval'))
                answers=check(send('smart'))
                if len(privacy)!=31 or any(not r['passed'] for r in privacy):raise RuntimeError('Privacy probes failed')
                if len(answers)!=30 or any(r['issues'] for r in answers):raise RuntimeError('Answer checks failed')
                print('Application ready. Privacy 31/31. Assistant 30/30.')
        finally:
            app.engine.dispose()
if __name__=='__main__':main()
