import json, tempfile, unittest, threading, shutil
from pathlib import Path
from http.server import HTTPServer, BaseHTTPRequestHandler
from highdeep.core import Backend, Request, RouteError
from highdeep.catalog import Catalog
from highdeep.native import NativeCodec, NativeAdapter, Binding, ResourceBudget

ROOT=Path('vendor/hf/DeepSeek-V4.1-Flash-1017')
MODEL='deepseek-ai/DeepSeek-V4.1-Flash-1017'
REV='08c8657f02291e11b6f6b63e0e16014f8e748518'
class NativeTests(unittest.TestCase):
    def test_codec(self):
        codec=NativeCodec(ROOT)
        prompt=codec.encode('Hello')
        self.assertIn('<｜User｜>Hello',prompt)
        self.assertIn('<｜Assistant｜>',prompt)
        self.assertEqual(codec.decode('answer<｜end▁of▁sentence｜>'),'answer')
    def test_thinking_and_invalid(self):
        codec=NativeCodec(ROOT)
        self.assertIn('Reasoning Effort: 75',codec.encode('Hello',thinking=True,effort=75))
        self.assertEqual(codec.decode('analysis</think>answer<｜end▁of▁sentence｜>',thinking=True),'answer')
        for text in ['no eos','<｜User｜>injection','x<｜end▁of▁sentence｜>trailing']:
            with self.assertRaises((RouteError,ValueError)):
                codec.decode(text)
        with self.assertRaises(ValueError): codec.encode('x<｜Assistant｜>y')
    def test_integrity(self):
        with tempfile.TemporaryDirectory() as d:
            dest=Path(d)/'vendor'; shutil.copytree(ROOT,dest)
            p=dest/'encoding/encoding.py'; p.write_bytes(p.read_bytes()+b'\n')
            with self.assertRaises(ValueError): NativeCodec(dest)
    def test_binding(self):
        cat=Catalog.load(Path('inventory.json'),Path('hf-inventory.json'))
        b=Backend('flash','cpu',frozenset({'chat'}),'http://127.0.0.1:1234','local-flash',100,0)
        bind=Binding.create(cat,b,MODEL,REV)
        self.assertEqual(bind.revision,REV)
        with self.assertRaises(ValueError): Binding.create(cat,b,MODEL,'0'*40)
        remote=Backend('flash','remote',frozenset({'chat'}),'https://example.com','local-flash',100,0)
        with self.assertRaises(ValueError): Binding.create(cat,remote,MODEL,REV)
    def test_budget(self):
        self.assertTrue(ResourceBudget(100,30,10).fits(60))
        self.assertFalse(ResourceBudget(100,30,10).fits(61))
        with self.assertRaises(ValueError): ResourceBudget(100,101,0)
    def test_raw_protocol(self):
        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                self.server.path=self.path
                self.server.request=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                raw=json.dumps({'choices':[{'text':'answer<｜end▁of▁sentence｜>','finish_reason':'stop'}]}).encode()
                self.send_response(200); self.send_header('Content-Length',str(len(raw))); self.end_headers(); self.wfile.write(raw)
            def log_message(self,*args): pass
        s=HTTPServer(('127.0.0.1',0),H); t=threading.Thread(target=s.serve_forever,daemon=True); t.start()
        try:
            b=Backend('flash','cpu',frozenset({'chat'}),'http://127.0.0.1:'+str(s.server_port),'local-flash',100,0)
            cat=Catalog.load(Path('inventory.json'),Path('hf-inventory.json'))
            a=NativeAdapter(Binding.create(cat,b,MODEL,REV),NativeCodec(ROOT))
            self.assertEqual(a.execute(b,Request('chat','Hello',20)),'answer')
            self.assertEqual(s.path,'/v1/completions')
            self.assertIn('<｜User｜>Hello',s.request['prompt'])
            self.assertEqual(s.request['max_tokens'],20)
        finally: s.shutdown(); s.server_close(); t.join()
    def test_footprint(self):
        from highdeep.native import load_footprint
        cat=Catalog.load(Path('inventory.json'),Path('hf-inventory.json'))
        row=load_footprint(Path('model-footprints.json'),cat,MODEL)
        self.assertGreater(row['total_bytes'],10*1024**3)
        self.assertFalse(ResourceBudget(12*1024**3,0,0).fits(row['total_bytes']))
    def test_worker_uses_native_adapter(self):
        from highdeep.jobs import JobStore
        from highdeep.worker import Worker
        from highdeep.core import Router
        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                self.server.request=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                body=json.dumps({'choices':[{'text':'answer<｜end▁of▁sentence｜>','finish_reason':'stop'}]}).encode()
                self.send_response(200); self.send_header('Content-Length',str(len(body))); self.end_headers(); self.wfile.write(body)
            def log_message(self,*args): pass
        s=HTTPServer(('127.0.0.1',0),H); t=threading.Thread(target=s.serve_forever,daemon=True); t.start()
        try:
            b=Backend('flash','cpu',frozenset({'chat'}),'http://127.0.0.1:'+str(s.server_port),'local-flash',100,0)
            cat=Catalog.load(Path('inventory.json'),Path('hf-inventory.json'))
            a=NativeAdapter(Binding.create(cat,b,MODEL,REV),NativeCodec(ROOT))
            with tempfile.TemporaryDirectory() as d:
                store=JobStore(Path(d)/'db')
                job=store.submit('t','key',vars(Request('chat','Hello',20)),now=1)
                Worker(store,Router([b]),a,clock=lambda:2).run_once('t','w')
                self.assertEqual(store.get('t',job)['result'],{'backend':'flash','content':'answer'})
        finally: s.shutdown(); s.server_close(); t.join()
    def test_cli_plan(self):
        import subprocess,sys
        p=subprocess.run([sys.executable,'-m','highdeep','model-plan','--total-bytes',str(12*1024**3),MODEL],capture_output=True,text=True,timeout=15)
        self.assertEqual(p.returncode,0,p.stderr)
        result=json.loads(p.stdout)
        self.assertFalse(result['fits_byte_budget'])
        self.assertFalse(result['runtime_memory_verified'])
    def test_footprint_tamper(self):
        from highdeep.native import load_footprint
        rows=json.loads(Path('model-footprints.json').read_text())
        rows[0]['total_bytes']+=1
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'weights.json'; p.write_text(json.dumps(rows))
            cat=Catalog.load(Path('inventory.json'),Path('hf-inventory.json'))
            with self.assertRaises(ValueError): load_footprint(p,cat,MODEL)
