import tempfile, unittest, threading, json
from pathlib import Path
from http.server import HTTPServer
from test_vision import PNG, Handler
from highdeep.jobs import JobStore
from highdeep.core import Backend, HttpAdapter, Request
from highdeep.vision import ImageInput
from highdeep.pipeline import ArtifactStore, PipelineWorker, reconcile
from highdeep.workflows import WorkflowEngine

class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'db'
        self.store=JobStore(self.path); self.art=ArtifactStore(self.store)
    def test_artifacts(self):
        ident=self.art.put('t',ImageInput(PNG))
        self.assertEqual(ident,self.art.put('t',ImageInput(PNG)))
        self.assertEqual(ArtifactStore(JobStore(self.path)).get('t',ident).data,PNG)
        with self.assertRaises(ValueError): self.art.get('other',ident)
    def test_quota(self):
        a=ArtifactStore(self.store,max_bytes=1)
        with self.assertRaises(ValueError): a.put('t',ImageInput(PNG))
    def test_vision_workflow(self):
        s=HTTPServer(('127.0.0.1',0),Handler)
        t=threading.Thread(target=s.serve_forever,daemon=True);t.start()
        try:
            b=Backend('vision','cpu',frozenset({'vision'}),'http://127.0.0.1:'+str(s.server_port),'m',100,0)
            ident=self.art.put('t',ImageInput(PNG))
            steps=[{'id':'see','capability':'vision','prompt':'Describe','max_tokens':20,'artifacts':[ident],'expected':'pixel'}]
            e=WorkflowEngine(self.store); w=e.create('t','k',steps,token_budget=20,now=1)
            reconcile(e,'t',now=2)
            worker=PipelineWorker(self.store,[b],clock=lambda:3)
            self.assertIsNotNone(worker.run_once('t','w'))
            self.assertEqual(reconcile(e,'t',now=4)[0]['state'],'succeeded')
            self.assertEqual(s.received['messages'][0]['content'][1]['type'],'image_url')
        finally:s.shutdown();s.server_close();t.join()
    def test_missing_artifact(self):
        e=WorkflowEngine(self.store)
        with self.assertRaises(ValueError):
            e.create('t','k',[{'id':'see','capability':'vision','prompt':'Describe','max_tokens':20,'artifacts':['0'*64]}],token_budget=20,now=1)
    def test_text_worker_does_not_claim_vision(self):
        from highdeep.worker import Worker
        from highdeep.core import Router
        ident=self.art.put('t',ImageInput(PNG))
        j=self.art.submit('t','k','Describe',20,[ident],now=1)
        b=Backend('text','cpu',frozenset({'chat'}),'http://127.0.0.1:1234','m',100,0)
        self.assertIsNone(Worker(self.store,Router([b]),HttpAdapter(),clock=lambda:2).run_once('t','w'))
        self.assertEqual(self.store.get('t',j)['state'],'queued')
    def test_remote_vision_denied(self):
        b=Backend('v','remote',frozenset({'vision'}),'https://example.com','m',100,0)
        with self.assertRaises(ValueError): PipelineWorker(self.store,[b])
    def test_corrupted_artifact_fails_closed(self):
        ident=self.art.put('t',ImageInput(PNG))
        with self.store._tx() as db:
            db.execute('UPDATE image_artifacts SET data=? WHERE tenant=? AND digest=?',(b'x','t',ident))
        with self.assertRaises(ValueError): self.art.get('t',ident)
    def test_exact_capability_budget(self):
        a=self.store.submit('t','a',vars(Request('chat','x',100)),now=1)
        b=self.store.submit('t','b',vars(Request('math','y',100)),now=2)
        j=self.store.claim('t','w',now=3,lease_seconds=30,capability_limits={'chat':20,'math':200})
        self.assertEqual(j['id'],b)
        self.assertEqual(self.store.get('t',a)['state'],'queued')
    def test_reconcile_tenant_and_rotation(self):
        e=WorkflowEngine(self.store)
        steps=[{'id':'x','capability':'chat','prompt':'x','max_tokens':20}]
        a=e.create('t','a',steps,token_budget=20,now=1)
        b=e.create('t','b',steps,token_budget=20,now=2)
        c=e.create('other','c',steps,token_budget=20,now=1)
        self.assertEqual(reconcile(e,'t',now=3,limit=1)[0]['id'],a)
        self.assertEqual(reconcile(e,'t',now=4,limit=1)[0]['id'],b)
        self.assertEqual(e.status('other',c)['state'],'pending')
    def test_cli_mixed_pipeline(self):
        import subprocess,sys
        from test_core import Handler as TextHandler
        vision=HTTPServer(('127.0.0.1',0),Handler)
        text=HTTPServer(('127.0.0.1',0),TextHandler)
        threads=[threading.Thread(target=s.serve_forever,daemon=True) for s in (vision,text)]
        for t in threads:t.start()
        try:
            root=Path(self.tmp.name); image=root/'image.png';image.write_bytes(PNG)
            def cli(*args):
                p=subprocess.run([sys.executable,'-m','highdeep',*map(str,args)],capture_output=True,text=True,timeout=20)
                self.assertEqual(p.returncode,0,p.stderr)
                return p.stdout.strip()
            ident=cli('artifact-put','--db',self.path,'--tenant','t',image)
            cfg=root/'config.json'
            cfg.write_text(json.dumps([{'name':n,'hardware':'cpu','capabilities':[c],'endpoint':'http://127.0.0.1:'+str(s.server_port),'model':'m','max_tokens':100,'priority':0} for n,c,s in [('image','vision',vision),('text','chat',text)]]))
            e=WorkflowEngine(self.store)
            w=e.create('t','flow',[{'id':'see','capability':'vision','prompt':'Describe','max_tokens':20,'artifacts':[ident],'expected':'pixel'},{'id':'answer','capability':'chat','prompt':'Summarize','max_tokens':20,'depends_on':['see']}],token_budget=40,now=1)
            from highdeep.catalog import Catalog
            model=Catalog.load(Path('inventory.json'),Path('hf-inventory.json')).resolve('models','deepseek-ai/DeepSeek-R1-Distill-Qwen-1.5B')
            specialists=root/'specialists.json'
            specialists.write_text(json.dumps([{'backend':json.loads(cfg.read_text())[1],'model_id':model['id'],'revision':model['revision'],'protocol':'chat'}]))
            report=json.loads(cli('pipeline-drain','--db',self.path,'--tenant','t','--worker','local','--config',cfg,'--specialists',specialists))
            self.assertEqual(report['processed'],2)
            status=e.status('t',w)
            self.assertEqual(status['state'],'succeeded')
            self.assertIn('pixel',status['steps']['answer']['result']['content'])
        finally:
            for s in (vision,text):s.shutdown();s.server_close()
            for t in threads:t.join()
