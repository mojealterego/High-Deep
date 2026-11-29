import json, tempfile, threading, unittest
from pathlib import Path
from http.server import ThreadingHTTPServer
from highdeep.core import Backend, Request, RouteError
from highdeep.jobs import JobStore, Conflict
from highdeep.fabric import Dispatcher, probe_accelerators, Node, Coordinator, RemoteWorker, make_server

class FabricTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.store=JobStore(Path(self.tmp.name)/'db')
    def test_capability_claim(self):
        a=self.store.submit('t','a',vars(Request('math','x',10)),now=1)
        b=self.store.submit('t','b',vars(Request('chat','y',10)),now=2)
        j=self.store.claim('t','w',now=3,lease_seconds=30,capabilities={'chat'},max_tokens=20)
        self.assertEqual(j['id'],b)
        self.assertEqual(self.store.get('t',a)['state'],'queued')
    def test_dispatch(self):
        b=Backend('math','cpu',frozenset({'math'}),'http://127.0.0.1:1234','m',100,0)
        class Adapter:
            def execute(self,b,r): return '42'
        d=Dispatcher([(b,Adapter())])
        self.assertEqual(d.execute(Request('math','x',20)),('math','42'))
        with self.assertRaises(RouteError): d.execute(Request('chat','x',20))
    def test_probe(self):
        r=probe_accelerators()
        self.assertIn('cpu',r)
        self.assertIsInstance(r['cuda']['available'],bool)
        self.assertIsInstance(r['ascend']['available'],bool)
        self.assertFalse(r['cuda']['kernel_verified'])
    def test_coordinator_scope_and_fence(self):
        node=Node('n','t','a'*32,frozenset({'math'}),20)
        c=Coordinator(self.store,[node],clock=lambda:10)
        j=self.store.submit('t','key',vars(Request('math','x',10)),now=1)
        self.store.submit('other','key',vars(Request('math','secret',10)),now=1)
        with self.assertRaises(PermissionError): c.authenticate('n','b'*32)
        job=c.claim(c.authenticate('n','a'*32))
        self.assertEqual(job['id'],j)
        with self.assertRaises(Conflict): c.finish(node,j,'wrong',{'backend':'m','content':'x'})
        c.finish(node,j,job['lease'],{'backend':'m','content':'42'})
        self.assertEqual(self.store.get('t',j)['result']['content'],'42')
        self.assertIsNone(c.claim(node))
    def test_http_worker(self):
        node=Node('n','t','a'*32,frozenset({'math'}),20)
        c=Coordinator(self.store,[node])
        server=make_server('127.0.0.1',0,c)
        thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
        try:
            import time
            job=self.store.submit('t','key',vars(Request('math','x',10)),now=time.time())
            b=Backend('math','cpu',frozenset({'math'}),'http://127.0.0.1:1234','m',100,0)
            class Adapter:
                def execute(self,b,r): return '42'
            w=RemoteWorker('http://127.0.0.1:'+str(server.server_port),node,Dispatcher([(b,Adapter())]))
            self.assertEqual(w.run_once(),job)
            self.assertEqual(self.store.get('t',job)['result']['content'],'42')
            self.assertIsNone(w.run_once())
        finally: server.shutdown(); server.server_close(); thread.join()
    def test_worker_capacity_and_owner(self):
        a=Node('a','t','a'*32,frozenset({'math'}),20)
        b=Node('b','t','b'*32,frozenset({'math'}),20)
        c=Coordinator(self.store,[a,b],clock=lambda:10)
        for k in ('x','y'): self.store.submit('t',k,vars(Request('math',k,10)),now=1)
        j=c.claim(a)
        self.assertIsNone(c.claim(a))
        with self.assertRaises(Conflict): c.finish(b,j['id'],j['lease'],None)
        self.assertNotEqual(c.claim(b)['id'],j['id'])
    def test_accelerator_fail_closed(self):
        b=Backend('gpu','cuda',frozenset({'chat'}),'http://127.0.0.1:1234','m',100,0)
        with self.assertRaises(ValueError): Dispatcher([(b,object())],hardware={'cuda':{'available':False}})
        b=Backend('remote','remote',frozenset({'chat'}),'https://example.com','m',100,0)
        with self.assertRaises(ValueError): Dispatcher([(b,object())])
    def test_specialist_config(self):
        from highdeep.fabric import load_dispatcher
        from highdeep.catalog import Catalog
        c=Catalog.load(Path('inventory.json'),Path('hf-inventory.json'))
        row=c.resolve('models','deepseek-ai/DeepSeek-R1-Distill-Qwen-1.5B')
        spec={'backend':{'name':'reason','hardware':'cpu','capabilities':['reasoning'],'endpoint':'http://127.0.0.1:1234','model':'local-r1','max_tokens':128,'priority':0},'model_id':row['id'],'revision':row['revision'],'protocol':'chat'}
        p=Path(self.tmp.name)/'config.json'; p.write_text(json.dumps([spec]))
        self.assertEqual(load_dispatcher(p,c).backends[0].name,'reason')
        spec['revision']='0'*40;p.write_text(json.dumps([spec]))
        with self.assertRaises(ValueError): load_dispatcher(p,c)
    def test_node_coverage(self):
        b=Backend('chat','cpu',frozenset({'chat'}),'http://127.0.0.1:1234','m',100,0)
        d=Dispatcher([(b,object())])
        n=Node('n','t','a'*32,frozenset({'math'}),20)
        with self.assertRaises(ValueError): RemoteWorker('http://127.0.0.1:1234',n,d)
    def test_kernel_probe_cpu(self):
        from highdeep.fabric import smoke_kernel
        r=smoke_kernel('cpu')
        self.assertIn('verified',r)
        if r['verified']: self.assertEqual(r['result'],[19.0,22.0,43.0,50.0])
        else: self.assertIn('reason',r)
    def test_subprocess_worker_and_backend(self):
        import os,subprocess,sys,time
        from http.server import HTTPServer
        from test_core import Handler
        from highdeep.catalog import Catalog
        root=Path(self.tmp.name)
        token='x'*32
        nodes=root/'nodes.json'; nodes.write_text(json.dumps([{'name':'node','tenant':'t','token_env':'HD_TEST_NODE','capabilities':['chat'],'max_tokens':20}]))
        model=Catalog.load(Path('inventory.json'),Path('hf-inventory.json')).resolve('models','deepseek-ai/DeepSeek-R1-Distill-Qwen-1.5B')
        backend=HTTPServer(('127.0.0.1',0),Handler)
        coord=make_server('127.0.0.1',0,Coordinator(self.store,[Node('node','t',token,frozenset({'chat'}),20)]))
        threads=[threading.Thread(target=s.serve_forever,daemon=True) for s in (backend,coord)]
        for t in threads: t.start()
        try:
            spec=root/'spec.json'; spec.write_text(json.dumps([{'backend':{'name':'local','hardware':'cpu','capabilities':['chat'],'endpoint':'http://127.0.0.1:'+str(backend.server_port),'model':'m','max_tokens':100,'priority':0},'model_id':model['id'],'revision':model['revision'],'protocol':'chat'}]))
            job=self.store.submit('t','key',vars(Request('chat','hello',20)),now=time.time())
            p=subprocess.run([sys.executable,'-m','highdeep','fabric-work','--nodes',str(nodes),'--node','node','--coordinator','http://127.0.0.1:'+str(coord.server_port),'--specialists',str(spec)],env=dict(os.environ,HD_TEST_NODE=token),capture_output=True,text=True,timeout=15)
            self.assertEqual(p.returncode,0,p.stderr)
            self.assertEqual(json.loads(p.stdout)['processed'],1)
            self.assertEqual(self.store.get('t',job)['result'],{'backend':'local','content':'hello'})
        finally:
            for s in (backend,coord): s.shutdown(); s.server_close()
            for t in threads: t.join()
    def test_tls_required_for_public_bind(self):
        with self.assertRaises(ValueError):
            make_server('0.0.0.0',0,Coordinator(self.store,[Node('n','t','a'*32,frozenset({'chat'}),20)]))
    def test_http_unauthorized(self):
        import http.client
        server=make_server('127.0.0.1',0,Coordinator(self.store,[Node('n','t','a'*32,frozenset({'chat'}),20)]))
        t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
        try:
            conn=http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=5)
            conn.request('POST','/v1/claim',body='{}',headers={'Authorization':'Bearer '+'z'*32,'X-Node':'n','Content-Type':'application/json'})
            with conn.getresponse() as r:
                self.assertEqual(r.status,401);r.read()
            conn.close()
        finally: server.shutdown();server.server_close();t.join()
    def test_worker_needs_only_own_secret(self):
        import os
        from unittest.mock import patch
        from highdeep.fabric import load_nodes
        path=Path(self.tmp.name)/'nodes.json'
        path.write_text(json.dumps([{'name':n,'tenant':'t','token_env':'HD_'+n.upper(),'capabilities':['chat'],'max_tokens':20} for n in ('one','two')]))
        with patch.dict(os.environ,{'HD_ONE':'a'*32},clear=True):
            self.assertEqual([n.name for n in load_nodes(path,selected='one')],['one'])
            with self.assertRaises(ValueError): load_nodes(path)
