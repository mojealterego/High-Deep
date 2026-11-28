"""Explicit opt-in image inference via an OpenAI-compatible transport."""
import base64
from dataclasses import dataclass, field
from pathlib import Path
import stat
from urllib.parse import urlsplit
from .core import Request, RouteError

_MAX_IMAGE=4*1024*1024
_MAX_TOTAL=8*1024*1024

@dataclass(frozen=True)
class ImageInput:
    data: bytes=field(repr=False)
    mime: str=field(init=False)
    def __post_init__(self):
        if not isinstance(self.data,bytes) or not 1<=len(self.data)<=_MAX_IMAGE:
            raise ValueError('Invalid image size')
        raw=self.data
        if len(raw)>=45 and raw.startswith(b'\x89PNG\r\n\x1a\n') and raw[12:16]==b'IHDR' and raw[-8:-4]==b'IEND':
            mime='image/png'
        elif len(raw)>=16 and raw.startswith(b'\xff\xd8\xff') and raw.endswith(b'\xff\xd9'):
            mime='image/jpeg'
        else:
            raise ValueError('Unsupported or truncated image; use PNG/JPEG')
        object.__setattr__(self,'mime',mime)
    @classmethod
    def from_file(cls,path: Path):
        if not stat.S_ISREG(path.stat().st_mode):
            raise ValueError('Expected a regular file')
        with path.open('rb') as f:
            return cls(f.read(_MAX_IMAGE+1))
    def part(self):
        return {'type':'image_url','image_url':{'url':'data:'+self.mime+';base64,'+base64.b64encode(self.data).decode('ascii')}}

@dataclass(frozen=True)
class VisionRequest:
    prompt: str
    max_tokens: int
    images: tuple
    capability: str=field(default='vision',init=False)
    def __post_init__(self):
        Request('vision',self.prompt,self.max_tokens)
        if not isinstance(self.images,tuple) or not 1<=len(self.images)<=4 or any(not isinstance(x,ImageInput) for x in self.images):
            raise ValueError('Expected 1–4 image inputs')
        if sum(len(x.data) for x in self.images)>_MAX_TOTAL:
            raise ValueError('Combined image size exceeds budget')

class VisionAdapter:
    def __init__(self,transport,*,allow_remote=False):
        if type(allow_remote) is not bool:
            raise ValueError('Invalid remote policy')
        self.transport=transport
        self.allow_remote=allow_remote
    def execute(self,backend,request):
        if not isinstance(request,VisionRequest) or 'vision' not in backend.capabilities or request.max_tokens>backend.max_tokens:
            raise RouteError('Vision capability or budget mismatch')
        if not self.allow_remote and urlsplit(backend.endpoint).hostname not in ('127.0.0.1','::1'):
            raise RouteError('Remote image transmission requires explicit opt-in')
        content=[{'type':'text','text':request.prompt}]+[x.part() for x in request.images]
        return self.transport._complete(backend,content,request.max_tokens)
