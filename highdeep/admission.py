"""Offline, fail-closed screening of proposed exact dependency pins.

Evidence is a trusted, versioned repository snapshot, not a signed attestation.
A clean advisory screen is neither a build authorization nor a safety guarantee.
"""
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
import gzip
import hashlib
import json
import re
from pathlib import Path
from .supplychain import _NAME, _VERSION

_MAX_FILE=16*1024*1024
_ECOSYSTEMS=frozenset(('PyPI','npm','crates.io'))
_LICENSE_KEYS=frozenset(('license','license_name','license_link'))

def card_license(text):
    """Read only simple scalar declarations in the initial model-card header."""
    lines=text.lstrip('\ufeff').splitlines()
    if not lines or lines[0]!='---':return {}
    result={}
    for line in lines[1:129]:
        if line=='---':return result
        m=re.fullmatch(r'(license|license_name|license_link):\s*(.*?)\s*',line)
        if m:
            key,value=m.groups()
            if key in result or not value or len(value)>512 or value[0] in '[{>|&*!#':
                return {}
            if value[0] in ('"',"'"):
                if len(value)<2 or value[-1]!=value[0]:return {}
                value=value[1:-1]
            if not value or any(ord(c)<32 for c in value):return {}
            result[key]=value
    return {}

def _key(row):
    if not isinstance(row,dict):raise ValueError('Expected package object')
    e,n,v=(row.get(k) for k in ('ecosystem','name','version'))
    if not isinstance(e,str) or e not in _ECOSYSTEMS or not isinstance(n,str) or not isinstance(v,str) or not _NAME.fullmatch(n) or not _VERSION.fullmatch(v):
        raise ValueError('Expected exact ecosystem/name/version')
    if e=='PyPI':n=re.sub(r'[-_.]+','-',n).lower()
    return e,n,v

def _read(path):
    with path.open('rb') as f: data=f.read(_MAX_FILE+1)
    if len(data)>_MAX_FILE:raise ValueError('Evidence file exceeds limit')
    return data

def _load(data,name):
    if name.endswith('.gz'):
        import io
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as f:data=f.read(_MAX_FILE+1)
        if len(data)>_MAX_FILE:raise ValueError('Evidence expansion exceeds limit')
    return json.loads(data)

@dataclass(frozen=True)
class Admission:
    sources: dict
    packages: dict
    nested: dict
    scanned_at: datetime
    @classmethod
    def load(cls,root):
        root=Path(root)
        manifest=json.loads(_read(root/'admission-manifest.json'))
        expected={'summary.json','source-disposition.json','nested-evidence.json','pypi-osv.json','npm-osv.json.gz','cargo-osv.json'}
        if not isinstance(manifest,dict) or set(manifest)!=expected:raise ValueError('Invalid admission manifest')
        loaded={}
        for name,digest in manifest.items():
            if not isinstance(digest,str) or not re.fullmatch('[0-9a-f]{64}',digest):
                raise ValueError('Invalid evidence digest')
            raw=_read(root/name)
            if hashlib.sha256(raw).hexdigest()!=digest:raise ValueError('Evidence integrity mismatch: '+name)
            loaded[name]=_load(raw,name)
        summary=loaded['summary.json']
        scanned=datetime.fromisoformat(summary['scanned_utc'])
        if scanned.utcoffset() is None:raise ValueError('Scan timestamp has no timezone')
        sources={}
        for row in loaded['source-disposition.json']:
            key=(row['kind'],row['id'],row['revision'])
            if key in sources or row['execution']!='reference_only' or not re.fullmatch('[0-9a-f]{40}',row['revision']):
                raise ValueError('Invalid source disposition')
            sources[key]=row
        if len(sources)!=summary['repositories']:raise ValueError('Incomplete source disposition')
        packages={}
        for filename in ('pypi-osv.json','npm-osv.json.gz','cargo-osv.json'):
            for row in loaded[filename]:
                key=_key(row)
                if key in packages or row.get('status') not in ('scanned','unavailable') or not isinstance(row.get('vulnerabilities'),list) or any(not isinstance(v,str) or not v for v in row['vulnerabilities']):
                    raise ValueError('Invalid scan record')
                packages[key]=row
        if len(packages)!=summary['packages'] or sum(x['status']=='scanned' for x in packages.values())!=summary['scanned_packages']:
            raise ValueError('Incomplete package evidence')
        nested=loaded['nested-evidence.json']
        if len(nested['edges'])!=summary['nested_gitlinks']:raise ValueError('Incomplete nested evidence')
        return cls(sources,packages,nested,scanned)
    def check_pins(self,rows,*,now=None):
        if not isinstance(rows,list) or not 1<=len(rows)<=10000:
            raise ValueError('Expected 1–10000 proposed exact dependency pins')
        now=datetime.now(timezone.utc) if now is None else now
        if not isinstance(now,datetime) or now.utcoffset() is None:raise ValueError('Invalid current timestamp')
        fresh=timedelta(0)<=now-self.scanned_at<=timedelta(days=7)
        results=[];seen=set()
        for row in rows:
            key=_key(row)
            if key in seen:raise ValueError('Duplicate proposed dependency')
            seen.add(key)
            known=self.packages.get(key)
            if not fresh:status='stale_scan'
            elif known is None:status='unknown_version'
            elif known['status']!='scanned':status='unscanned'
            elif known['vulnerabilities']:status='advisory_match'
            else:status='no_advisory_match'
            results.append(dict(ecosystem=key[0],name=key[1],version=key[2],status=status,
                vulnerabilities=known['vulnerabilities'] if known else []))
        return {'passed':all(r['status']=='no_advisory_match' for r in results),
            'scope':'exact-pin advisory screening only; not deployment authorization',
            'scan_timestamp':self.scanned_at.isoformat(),'results':results}
    def source_status(self,kind,ident,revision):
        row=self.sources.get((kind,ident,revision))
        return dict(row) if row is not None else {'kind':kind,'id':ident,'revision':revision,'execution':'reference_only','license_status':'unknown_source'}
