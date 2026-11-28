import base64, json, tempfile, threading, unittest
from pathlib import Path
from http.server import HTTPServer, BaseHTTPRequestHandler
from highdeep.core import Backend, Router, RouteError, HttpAdapter
from highdeep.vision import VisionRequest, ImageInput, VisionAdapter

PNG=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jR1sAAAAASUVORK5CYII=')
class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        self.server.received=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        raw=b'{"choices":[{"message":{"content":"pixel"}}]}'
        self.send_response(200); self.send_header('Content-Length',str(len(raw))); self.end_headers(); self.wfile.write(raw)
    def log_message(self,*args): pass

class VisionTests(unittest.TestCase):
    def setUp(self):
        self.s=HTTPServer(('127.0.0.1',0),Handler)
        self.t=threading.Thread(target=self.s.serve_forever,daemon=True); self.t.start()
        self.addCleanup(self.s.server_close); self.addCleanup(self.t.join); self.addCleanup(self.s.shutdown)
        self.b=Backend('local','cpu',frozenset({'vision'}),'http://127.0.0.1:'+str(self.s.server_port),'m',100,0)
        self.image=ImageInput(PNG)
    def test_local_wire_protocol(self):
        req=VisionRequest('Describe image',20,(self.image,))
        name=Router([self.b]).choose(req).name
        self.assertEqual(name,'local')
        self.assertEqual(VisionAdapter(HttpAdapter()).execute(self.b,req),'pixel')
        parts=self.s.received['messages'][0]['content']
        self.assertEqual(parts[0],{'type':'text','text':'Describe image'})
        self.assertEqual(parts[1]['image_url']['url'],'data:image/png;base64,'+base64.b64encode(PNG).decode())
    def test_remote_denied_before_transport(self):
        b=Backend('remote','remote',frozenset({'vision'}),'https://example.com','m',100,0)
        with self.assertRaises(RouteError): VisionAdapter(HttpAdapter()).execute(b,VisionRequest('x',20,(self.image,)))
    def test_invalid_images(self):
        for raw in (b'',b'GIF89a',b'x'* (4*1024*1024+1),b'\x89PNG\r\n\x1a\n'):
            with self.subTest(size=len(raw)):
                with self.assertRaises(ValueError): ImageInput(raw)
    def test_limits(self):
        with self.assertRaises(ValueError): VisionRequest('x',20,())
        with self.assertRaises(ValueError): VisionRequest('x',20,(self.image,)*5)
        with self.assertRaises(ValueError): VisionRequest('x',0,(self.image,))
    def test_file_input(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'image'; p.write_bytes(PNG)
            self.assertEqual(ImageInput.from_file(p).mime,'image/png')
    def test_text_backend_denied(self):
        b=Backend('text','cpu',frozenset({'chat'}),self.b.endpoint,'m',100,0)
        with self.assertRaises(RouteError): VisionAdapter(HttpAdapter()).execute(b,VisionRequest('x',20,(self.image,)))
    def test_cli_filters_remote_and_local_file(self):
        import subprocess,sys
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); image=root/'photo.png'; image.write_bytes(PNG)
            config=root/'backends.json'
            config.write_text(json.dumps([{'name':'remote','hardware':'remote','capabilities':['vision'],'endpoint':'https://example.com','model':'m','max_tokens':100,'priority':0},{'name':'local','hardware':'cpu','capabilities':['vision'],'endpoint':self.b.endpoint,'model':'m','max_tokens':100,'priority':1}]))
            p=subprocess.run([sys.executable,'-m','highdeep','vision','--config',str(config),'--image',str(image),'--max-tokens','20','Describe'],capture_output=True,text=True,timeout=15)
            self.assertEqual(p.returncode,0,p.stderr)
            self.assertEqual(p.stdout.strip(),'pixel')
    def test_remote_opt_in(self):
        class Capture:
            def _complete(self,b,content,tokens): return content[0]['text']
        b=Backend('remote','remote',frozenset({'vision'}),'https://example.com','m',100,0)
        self.assertEqual(VisionAdapter(Capture(),allow_remote=True).execute(b,VisionRequest('hello',20,(self.image,))),'hello')
