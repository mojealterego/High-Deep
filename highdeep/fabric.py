"""Authenticated coordinator, specialist dispatch and conservative accelerator discovery."""
from dataclasses import dataclass, field
import hmac
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import platform
import re
import shutil
import subprocess
import threading
import time
from urllib.parse import urlsplit
from .core import Backend, HttpAdapter, Request, Router, RouteError
from .native import NativeAdapter, NativeCodec, Binding
from pathlib import Path
import sys
from .adaptive import AdaptiveExecutor
from .jobs import Conflict, _label, _json

CAPS=frozenset(('chat','code','math','reasoning'))
MAX_BODY=1024*1024
LOOPBACK=('127.0.0.1','::1')

def probe_accelerators():
    report={'cpu':{'available':True,'architecture':platform.machine(),'logical_cpus':os.cpu_count(),'kernel_verified':False}}
    for kind,tool,args in [('cuda','nvidia-smi',['--query-gpu=name,memory.free','--format=csv,noheader,nounits']),('ascend','npu-smi',['info'])]:
        path=shutil.which(tool)
        info={'available':False,'utility_present':bool(path),'kernel_verified':False}
        if path:
            try:
                proc=subprocess.run([path,*args],capture_output=True,text=True,timeout=5,check=False)
                info['available']=proc.returncode==0 and bool(proc.stdout.strip()) and (kind!='cuda' or any(re.search(r',\s*\d+\s*$',line) for line in proc.stdout.splitlines()))
                info['probe_exit_code']=proc.returncode
            except (OSError,subprocess.TimeoutExpired):
                info['probe_error']=True
        report[kind]=info
    return report

class Dispatcher:
    def __init__(self, bindings, *, allow_remote=False, hardware=None):
        if type(allow_remote) is not bool: raise ValueError('Invalid remote policy')
        self.bindings={}
        seen=set()
        backends=[]
        hardware=probe_accelerators() if hardware is None else hardware
        for b,a in bindings:
            if b.name in seen: raise ValueError('Duplicate specialist backend')
            seen.add(b.name)
            local=urlsplit(b.endpoint).hostname in LOOPBACK
            if not local and not allow_remote: continue
            if local and b.hardware in ('cuda','ascend') and not hardware.get(b.hardware,{}).get('available',False): continue
            if not b.capabilities <= CAPS: raise ValueError('Dispatcher supports text capabilities only')
            self.bindings[b.name]=a
            backends.append(b)
        if not backends: raise ValueError('No admitted specialist backends')
        self.backends=Router(backends).backends
        self.executor=AdaptiveExecutor(self.backends,self)
    def execute(self,*args):
        if len(args)==1:
            return self.executor.execute(args[0])
        if len(args)!=2: raise TypeError('Expected request or backend and request')
        b,r=args
        if b not in self.backends: raise RouteError('Backend not admitted')
        return self.bindings[b.name].execute(b,r)
    def metrics(self): return self.executor.metrics()

@dataclass(frozen=True)
class Node:
    name:str
    tenant:str
    token:str=field(repr=False)
    capabilities:frozenset
    max_tokens:int
    def __post_init__(self):
        _label(self.name); _label(self.tenant)
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',self.name) or not isinstance(self.token,str) or not re.fullmatch(r'[A-Za-z0-9_-]{32,256}',self.token):
            raise ValueError('Invalid node identity or token')
        if not isinstance(self.capabilities,frozenset) or not self.capabilities or not self.capabilities<=CAPS or type(self.max_tokens) is not int or not 1<=self.max_tokens<=131072:
            raise ValueError('Invalid node capabilities')

class Coordinator:
    def __init__(self,store,nodes,*,clock=time.time,lease_seconds=180):
        self.store,self.clock,self.lease_seconds=store,clock,lease_seconds
        self.nodes={n.name:n for n in nodes}
        if not nodes or len(self.nodes)!=len(nodes) or len({n.token for n in nodes})!=len(nodes):
            raise ValueError('Duplicate or absent node credentials')
        if type(lease_seconds) is not int or not 1<=lease_seconds<=3600: raise ValueError('Invalid lease duration')
    def authenticate(self,name,token):
        node=self.nodes.get(name)
        if not node or not isinstance(token,str) or not hmac.compare_digest(node.token,token):
            raise PermissionError('Invalid node credentials')
        return node
    def claim(self,node):
        job=self.store.claim(node.tenant,'fabric:'+node.name,now=self.clock(),lease_seconds=self.lease_seconds,capabilities=node.capabilities,max_tokens=node.max_tokens,max_active=1)
        return None if job is None else {k:job[k] for k in ('id','payload','lease','expires')}
    def finish(self,node,job,lease,result):
        if result is None:
            self.store.fail(node.tenant,job,lease,now=self.clock(),worker='fabric:'+node.name)
        else:
            if not isinstance(result,dict) or set(result)!={'backend','content'} or not isinstance(result['backend'],str) or not isinstance(result['content'],str):
                raise ValueError('Invalid worker result')
            _label(result['backend']); _json(result)
            self.store.complete(node.tenant,job,lease,result,now=self.clock(),worker='fabric:'+node.name)

class _BoundedServer(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,*args):
        self.slots=threading.BoundedSemaphore(16)
        self.tls_context=None
        super().__init__(*args)
    def process_request(self,request,address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request); return
        try: super().process_request(request,address)
        except BaseException:
            self.slots.release(); raise
    def process_request_thread(self,request,address):
        try:
            if self.tls_context is not None:
                try: request=self.tls_context.wrap_socket(request,server_side=True)
                except OSError:
                    self.shutdown_request(request); return
            super().process_request_thread(request,address)
        finally: self.slots.release()
    def get_request(self):
        sock,address=super().get_request()
        sock.settimeout(10)
        return sock,address

def make_server(host,port,coordinator,*,tls_context=None):
    if host not in LOOPBACK and tls_context is None:
        raise ValueError('Non-loopback server requires TLS')
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def reply(self,status,value):
            raw=_json(value).encode()
            self.send_response(status); self.send_header('Content-Type','application/json')
            self.send_header('Content-Length',str(len(raw))); self.end_headers(); self.wfile.write(raw)
        def do_POST(self):
            try:
                header=self.headers.get('Authorization','')
                if not header.startswith('Bearer '): raise PermissionError()
                node=coordinator.authenticate(self.headers.get('X-Node',''),header[7:])
                if self.headers.get('Transfer-Encoding') or self.headers.get_content_type()!='application/json': raise ValueError()
                lengths=self.headers.get_all('Content-Length',[])
                if len(lengths)!=1: raise ValueError()
                size=int(lengths[0])
                if not 1<=size<=MAX_BODY: raise ValueError()
                data=json.loads(self.rfile.read(size))
                if not isinstance(data,dict): raise ValueError()
                if self.path=='/v1/claim' and not data:
                    self.reply(200,{'job':coordinator.claim(node)})
                elif self.path=='/v1/finish' and set(data)=={'id','lease','result'}:
                    coordinator.finish(node,data['id'],data['lease'],data['result'])
                    self.reply(200,{'ok':True})
                else: self.reply(400,{'error':'invalid request'})
            except PermissionError: self.reply(401,{'error':'unauthorized'})
            except Conflict: self.reply(409,{'error':'lease conflict'})
            except (ValueError,TypeError,KeyError): self.reply(400,{'error':'invalid request'})
            except OSError: self.close_connection=True
    server=_BoundedServer((host,port),Handler)
    if tls_context is not None:
        server.tls_context=tls_context
    return server

class RemoteWorker:
    def __init__(self,endpoint,node,dispatcher,*,timeout=30):
        p=urlsplit(endpoint)
        if not p.hostname or p.username or p.password or p.query or p.fragment or p.path not in ('','/') or (p.scheme!='https' and not (p.scheme=='http' and p.hostname in LOOPBACK)):
            raise ValueError('Use HTTPS or explicit loopback HTTP')
        if not 0<timeout<=120: raise ValueError('Invalid timeout')
        if any(not any(cap in b.capabilities and b.max_tokens>=node.max_tokens for b in dispatcher.backends) for cap in node.capabilities):
            raise ValueError('Node advertises unsupported capability or budget')
        self.endpoint,self.node,self.dispatcher,self.timeout=p,node,dispatcher,timeout
    def _call(self,path,data):
        p=self.endpoint
        cls=http.client.HTTPSConnection if p.scheme=='https' else http.client.HTTPConnection
        conn=cls(p.hostname,p.port,timeout=self.timeout)
        try:
            conn.request('POST',path,body=_json(data).encode(),headers={'Authorization':'Bearer '+self.node.token,'X-Node':self.node.name,'Content-Type':'application/json'})
            with conn.getresponse() as response:
                if response.status!=200: raise RouteError('Coordinator HTTP '+str(response.status))
                raw=response.read(MAX_BODY+1)
            if len(raw)>MAX_BODY: raise RouteError('Coordinator response exceeds limit')
            return json.loads(raw)
        except (OSError,http.client.HTTPException,ValueError) as exc:
            raise RouteError('Coordinator transport failed') from exc
        finally: conn.close()
    def run_once(self):
        job=self._call('/v1/claim',{})['job']
        if job is None: return None
        result=None
        try:
            req=Request(**job['payload'])
            if req.capability not in self.node.capabilities or req.max_tokens>self.node.max_tokens: raise RouteError('Claim exceeds node contract')
            backend,content=self.dispatcher.execute(req)
            result={'backend':backend,'content':content}
            _json({'id':job['id'],'lease':job['lease'],'result':result})
        except (RouteError,ValueError,TypeError): result=None
        self._call('/v1/finish',{'id':job['id'],'lease':job['lease'],'result':result})
        return job['id']

def _read_config(path):
    with path.open('rb') as f: raw=f.read(MAX_BODY+1)
    if len(raw)>MAX_BODY: raise ValueError('Configuration exceeds limit')
    rows=json.loads(raw)
    if not isinstance(rows,list) or not 1<=len(rows)<=128:
        raise ValueError('Invalid configuration list')
    return rows

def load_nodes(path, *, selected=None):
    nodes=[]
    for row in _read_config(path):
        if not isinstance(row,dict) or set(row)!={'name','tenant','token_env','capabilities','max_tokens'}:
            raise ValueError('Invalid node configuration')
        if selected is not None and row['name'] != selected: continue
        env=row['token_env']
        if not isinstance(env,str) or not re.fullmatch(r'[A-Z_][A-Z0-9_]*',env):
            raise ValueError('Invalid node token environment variable')
        nodes.append(Node(row['name'],row['tenant'],os.environ.get(env,''),frozenset(row['capabilities']),row['max_tokens']))
    return nodes

def load_dispatcher(path,catalog,*,source=Path('vendor/hf/DeepSeek-V4.1-Flash-1017'),allow_remote=False):
    bindings=[]
    for row in _read_config(path):
        if not isinstance(row,dict) or set(row)!={'backend','model_id','revision','protocol'}:
            raise ValueError('Invalid specialist configuration')
        spec=row['backend']
        if not isinstance(spec,dict) or not isinstance(spec.get('capabilities'),list):
            raise ValueError('Invalid backend configuration')
        b=Backend(**dict(spec,capabilities=frozenset(spec['capabilities'])))
        try: record=catalog.resolve('models',row['model_id'])
        except KeyError as exc: raise ValueError('Model not found in official catalog') from exc
        if record['revision']!=row['revision']:
            raise ValueError('Specialist revision mismatch')
        if row['protocol']=='native':
            adapter=NativeAdapter(Binding.create(catalog,b,row['model_id'],row['revision']),NativeCodec(source))
        elif row['protocol']=='chat':
            adapter=HttpAdapter()
        else: raise ValueError('Unknown specialist protocol')
        bindings.append((b,adapter))
    return Dispatcher(bindings,allow_remote=allow_remote)

def smoke_kernel(kind):
    """Run a bounded real matrix multiplication using installed torch, no installation."""
    if kind not in ('cpu','cuda','ascend'): raise ValueError('Unknown accelerator')
    # Separate process bounds initialization and isolates optional native libraries.
    script="""import json,sys
kind=sys.argv[1]
try:
 import torch
 if kind=='ascend':
  import torch_npu
 device={'cpu':'cpu','cuda':'cuda:0','ascend':'npu:0'}[kind]
 a=torch.tensor([[1.,2.],[3.,4.]],device=device)
 b=torch.tensor([[5.,6.],[7.,8.]],device=device)
 result=(a@b).cpu().reshape(-1).tolist()
 print(json.dumps({'verified':result==[19.,22.,43.,50.],'result':result,'device':device}))
except (ImportError,RuntimeError,OSError,AttributeError):
 print(json.dumps({'verified':False,'reason':'runtime unavailable or kernel failed'}))
"""
    try:
        p=subprocess.run([sys.executable,'-I','-c',script,kind],capture_output=True,text=True,timeout=30,check=False)
        if p.returncode!=0: return {'verified':False,'reason':'kernel subprocess failed'}
        row=json.loads(p.stdout)
        if row.get('verified') is True and row.get('result')!=[19.,22.,43.,50.]:
            return {'verified':False,'reason':'incorrect kernel result'}
        if not row.get('verified'): row.setdefault('reason','incorrect kernel result')
        return row
    except (OSError,ValueError,subprocess.TimeoutExpired):
        return {'verified':False,'reason':'kernel probe unavailable or timed out'}
