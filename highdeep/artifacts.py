"""Immutable, tenant-scoped image artifacts stored transactionally in SQLite."""
import hashlib
import re
from .jobs import _label
from .core import Request
from .vision import ImageInput, VisionRequest

def init_artifacts(db):
    db.execute("""CREATE TABLE IF NOT EXISTS image_artifacts (
        tenant TEXT NOT NULL, digest TEXT NOT NULL, data BLOB NOT NULL,
        size INTEGER NOT NULL CHECK(size>0), PRIMARY KEY(tenant,digest))""")

def validate_refs(refs):
    if not isinstance(refs,list) or not 1<=len(refs)<=4 or any(
        not isinstance(x,str) or not re.fullmatch(r'[0-9a-f]{64}',x) for x in refs
    ):
        raise ValueError('Expected 1–4 image artifact SHA-256 references')

def check_refs(db,tenant,refs):
    validate_refs(refs)
    total=0
    for digest in refs:
        row=db.execute('SELECT size FROM image_artifacts WHERE tenant=? AND digest=?',(tenant,digest)).fetchone()
        if row is None: raise ValueError('Unknown image artifact')
        total+=row['size']
    if total>8*1024*1024: raise ValueError('Combined image size exceeds budget')

class ArtifactStore:
    def __init__(self,store,*,max_bytes=64*1024*1024):
        if type(max_bytes) is not int or not 1<=max_bytes<=1024**3:
            raise ValueError('Invalid artifact quota')
        self.store,self.max_bytes=store,max_bytes
        with store._tx() as db: init_artifacts(db)
    def put(self,tenant,image):
        _label(tenant)
        if not isinstance(image,ImageInput): raise ValueError('Expected image input')
        digest=hashlib.sha256(image.data).hexdigest()
        with self.store._tx() as db:
            row=db.execute('SELECT data FROM image_artifacts WHERE tenant=? AND digest=?',(tenant,digest)).fetchone()
            if row is not None:
                if row['data']!=image.data: raise ValueError('Artifact integrity failure')
                return digest
            used=db.execute('SELECT COALESCE(SUM(size),0) FROM image_artifacts WHERE tenant=?',(tenant,)).fetchone()[0]
            if used+len(image.data)>self.max_bytes: raise ValueError('Artifact quota exceeded')
            db.execute('INSERT INTO image_artifacts VALUES(?,?,?,?)',(tenant,digest,image.data,len(image.data)))
        return digest
    def get(self,tenant,digest):
        _label(tenant);validate_refs([digest])
        with self.store._tx() as db:
            row=db.execute('SELECT data,size FROM image_artifacts WHERE tenant=? AND digest=?',(tenant,digest)).fetchone()
            if row is None: raise ValueError('Unknown image artifact')
            raw=row['data']
            if len(raw)!=row['size'] or hashlib.sha256(raw).hexdigest()!=digest:
                raise ValueError('Artifact integrity failure')
            return ImageInput(raw)
    def submit(self,tenant,key,prompt,max_tokens,refs,*,now):
        _label(tenant)
        req=Request('vision',prompt,max_tokens)
        with self.store._tx() as db: check_refs(db,tenant,refs)
        return self.store.submit(tenant,key,dict(vars(req),artifacts=refs),now=now,max_attempts=1)
    def resolve(self,tenant,payload):
        if set(payload)!={'capability','prompt','max_tokens','artifacts'} or payload['capability']!='vision':
            raise ValueError('Invalid vision job')
        with self.store._tx() as db: check_refs(db,tenant,payload['artifacts'])
        return VisionRequest(payload['prompt'],payload['max_tokens'],tuple(self.get(tenant,r) for r in payload['artifacts']))
