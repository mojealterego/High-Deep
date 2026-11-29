"""Local multimodal pipeline and bounded durable workflow reconciliation."""
import time
from urllib.parse import urlsplit
from .artifacts import ArtifactStore
from .core import Request, Router, HttpAdapter, RouteError
from .vision import VisionAdapter
from .jobs import _label, _time, _json

TEXT=frozenset(('chat','code','math','reasoning'))

def reconcile(engine,tenant,*,now,limit=128):
    _label(tenant); _time(now)
    if type(limit) is not int or not 1<=limit<=128: raise ValueError('Invalid reconciliation limit')
    with engine.store._tx() as db:
        ids=[r['id'] for r in db.execute("""SELECT id FROM workflows WHERE tenant=? AND state IN ('pending','running')
            ORDER BY last_reconciled,created,id LIMIT ?""",(tenant,limit))]
    report=[]
    for ident in ids:
        snapshot=engine.advance(tenant,ident,now=now)
        report.append({'id':ident,'state':snapshot['state']})
    return report

class PipelineWorker:
    def __init__(self,store,backends,*,text_dispatcher=None,clock=time.time):
        self.store,self.clock=store,clock
        self.artifacts=ArtifactStore(store)
        self.transport=HttpAdapter()
        self.vision=VisionAdapter(self.transport)
        local=[b for b in backends if urlsplit(b.endpoint).hostname in ('127.0.0.1','::1') and b.hardware!='remote']
        if any(b.hardware in ("cuda","ascend") for b in local):
            from .fabric import probe_accelerators
            hardware=probe_accelerators()
            local=[b for b in local if b.hardware not in ("cuda","ascend") or hardware[b.hardware]["available"]]
        self.vision_router=Router([b for b in local if 'vision' in b.capabilities])
        self.text_router=Router([b for b in local if b.capabilities & TEXT])
        self.text_dispatcher=text_dispatcher
        text_backends=self.text_router.backends if text_dispatcher is None else text_dispatcher.backends
        self.limits={}
        for b in text_backends:
            for cap in b.capabilities & TEXT:
                self.limits[cap]=max(self.limits.get(cap,0),min(b.max_tokens,131072))
        for b in self.vision_router.backends:
            self.limits['vision']=max(self.limits.get('vision',0),min(b.max_tokens,131072))
        if not self.limits: raise ValueError('No admitted pipeline backend')
    def run_once(self,tenant,worker):
        j=self.store.claim(tenant,worker,now=self.clock(),lease_seconds=180,capability_limits=self.limits,max_active=1)
        if j is None: return None
        try:
            payload=j['payload']
            if payload['capability']=='vision':
                req=self.artifacts.resolve(tenant,payload)
                b=self.vision_router.choose(req)
                name,content=b.name,self.vision.execute(b,req)
            else:
                req=Request(**payload)
                if self.text_dispatcher is not None:
                    name,content=self.text_dispatcher.execute(req)
                else:
                    b=self.text_router.choose(req)
                    name,content=b.name,self.transport.execute(b,req)
            if not isinstance(content,str): raise ValueError('Invalid pipeline output')
            result={'backend':name,'content':content}
            _json(result)
        except (RouteError,ValueError,TypeError,KeyError):
            self.store.fail(tenant,j['id'],j['lease'],now=self.clock(),worker=worker)
        else:
            self.store.complete(tenant,j['id'],j['lease'],result,now=self.clock(),worker=worker)
        return j['id']
