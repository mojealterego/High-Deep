"""Verified upstream V4.1 codec and explicitly bound loopback raw inference."""
from dataclasses import dataclass
import hashlib
import http.client
import json
import os
from pathlib import Path
from types import ModuleType
from urllib.parse import urlsplit
from .core import Backend, RouteError

MODEL = 'deepseek-ai/DeepSeek-V4.1-Flash-1017'
REVISION = '08c8657f02291e11b6f6b63e0e16014f8e748518'
CODEC_SHA256 = '13231c592e958fb39e2af6001dae69d90e7a36b265702b9b390236fb387599e2'
_RESERVED = ('<｜', '｜>', '｜DSML｜', '<think>', '</think>', '<image>', '</image>')
_TEXT_CAPS = frozenset(('chat','code','math','reasoning'))

class NativeCodec:
    def __init__(self, root: Path):
        if not __debug__:
            raise ValueError('Native parser requires Python assertions enabled')
        path = root / 'encoding/encoding.py'
        with path.open('rb') as source:
            data = source.read(65537)
        if hashlib.sha256(data).hexdigest() != CODEC_SHA256:
            raise ValueError('Native codec does not match pinned source')
        # Execute only the exact previously reviewed upstream source bytes.
        module = ModuleType('_highdeep_verified_dsv41')
        exec(compile(data, str(path), 'exec', optimize=0), module.__dict__)
        self._module = module

    def encode(self, prompt, *, thinking=False, effort=75):
        if not isinstance(prompt,str) or not prompt.strip() or len(prompt.encode())>262144:
            raise ValueError('Invalid native prompt')
        if any(token in prompt for token in _RESERVED):
            raise ValueError('Reserved protocol token in user text')
        if type(thinking) is not bool or type(effort) is not int or not 1<=effort<=100:
            raise ValueError('Invalid thinking parameters')
        try:
            return self._module.encode_messages([{'role':'user','content':prompt}],
                thinking_mode='thinking' if thinking else 'chat', reasoning_effort=effort)
        except (AssertionError,ValueError,TypeError,KeyError) as exc:
            raise ValueError('Native encoding failed') from exc

    def decode(self, text, *, thinking=False):
        if not isinstance(text,str) or len(text.encode())>2*1024*1024:
            raise RouteError('Invalid native completion')
        try:
            result=self._module.parse_message_from_completion_text(text,'thinking' if thinking else 'chat')
            content=result['content']
            if result['tool_calls'] or not isinstance(content,str) or any(token in content for token in _RESERVED):
                raise RouteError('Unexpected native protocol content or tool call')
            return content
        except (AssertionError,ValueError,TypeError,KeyError,IndexError) as exc:
            raise RouteError('Malformed native completion') from exc

@dataclass(frozen=True)
class Binding:
    backend: Backend
    model_id: str
    revision: str
    @classmethod
    def create(cls, catalog, backend, model_id, revision):
        if model_id!=MODEL or revision!=REVISION:
            raise ValueError('Unsupported native codec/model revision')
        try: row=catalog.resolve('models',model_id)
        except KeyError as exc: raise ValueError('Unknown catalog model') from exc
        if row['revision']!=revision:
            raise ValueError('Catalog revision mismatch')
        if urlsplit(backend.endpoint).hostname not in ('127.0.0.1','::1') or backend.hardware=='remote':
            raise ValueError('Native raw endpoint must be loopback')
        if not backend.capabilities <= _TEXT_CAPS:
            raise ValueError('Native adapter supports text only')
        return cls(backend,model_id,revision)

@dataclass(frozen=True)
class ResourceBudget:
    total: int
    reserved: int
    overhead: int
    def __post_init__(self):
        if any(type(x) is not int or x<0 for x in (self.total,self.reserved,self.overhead)) or self.total<1 or self.reserved+self.overhead>self.total:
            raise ValueError('Invalid byte budget')
    def fits(self, required):
        if type(required) is not int or required<0:
            raise ValueError('Invalid required bytes')
        return required<=self.total-self.reserved-self.overhead

class NativeAdapter:
    def __init__(self,binding,codec,*,timeout=30):
        if not 0<timeout<=120: raise ValueError('Invalid timeout')
        self.binding,self.codec,self.timeout=binding,codec,timeout
    def execute(self,backend,request):
        if backend!=self.binding.backend or request.capability not in backend.capabilities or request.max_tokens>backend.max_tokens:
            raise RouteError('Native binding or request mismatch')
        thinking=request.capability=='reasoning'
        prompt=self.codec.encode(request.prompt,thinking=thinking)
        p=urlsplit(backend.endpoint)
        if p.hostname not in ('127.0.0.1','::1'):
            raise RouteError('Native transport requires loopback')
        transport=http.client.HTTPSConnection if p.scheme=='https' else http.client.HTTPConnection
        headers={'Content-Type':'application/json','Accept':'application/json'}
        if backend.token_env:
            key=os.environ.get(backend.token_env)
            if not key: raise RouteError('Backend credential unavailable')
            headers['Authorization']='Bearer '+key
        payload=json.dumps({'model':backend.model,'prompt':prompt,'max_tokens':request.max_tokens,'stream':False,'echo':False}).encode()
        conn=transport(p.hostname,p.port,timeout=self.timeout)
        try:
            conn.request('POST','/v1/completions',body=payload,headers=headers)
            with conn.getresponse() as response:
                if response.status!=200: raise RouteError('Native backend HTTP status '+str(response.status))
                raw=response.read(2*1024*1024+1)
            if len(raw)>2*1024*1024: raise RouteError('Native response exceeds limit')
            choice=json.loads(raw)['choices'][0]
            if choice.get('finish_reason')!='stop': raise RouteError('Native completion did not finish normally')
            return self.codec.decode(choice['text'],thinking=thinking)
        except (OSError,http.client.HTTPException,ValueError,KeyError,IndexError,TypeError) as exc:
            raise RouteError('Native transport or protocol failed') from exc
        finally:
            conn.close()

def load_footprint(path, catalog, model_id):
    with path.open('rb') as handle:
        data=handle.read(1024*1024+1)
    if len(data)>1024*1024: raise ValueError('Footprint manifest exceeds limit')
    rows=json.loads(data)
    if not isinstance(rows,list): raise ValueError('Invalid footprint manifest')
    selected=[r for r in rows if isinstance(r,dict) and r.get('model_id')==model_id]
    if len(selected)!=1: raise ValueError('Unknown or ambiguous model footprint')
    row=selected[0]
    try: model=catalog.resolve('models',model_id)
    except KeyError as exc: raise ValueError('Unknown catalog model') from exc
    if row.get('revision')!=model['revision'] or row.get('format')!='safetensors':
        raise ValueError('Footprint revision or format mismatch')
    files=row.get('files')
    if not isinstance(files,list) or not 1<=len(files)<=4096:
        raise ValueError('Invalid footprint file list')
    seen=set()
    total=0
    for f in files:
        if not isinstance(f,dict): raise ValueError('Invalid footprint entry')
        name=f.get('path')
        size=f.get('bytes')
        if not isinstance(name,str) or not name.endswith('.safetensors') or name.startswith('/') or '..' in name.split('/') or name in seen or type(size) is not int or size<=0:
            raise ValueError('Invalid footprint entry')
        seen.add(name)
        total+=size
    if type(row.get('total_bytes')) is not int or row['total_bytes']!=total:
        raise ValueError('Footprint size mismatch')
    return row
