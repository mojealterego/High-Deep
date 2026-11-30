"""Conservative source dependency evidence; never executes upstream code."""
import json
import re
from pathlib import PurePosixPath

_VERSION = re.compile(r'[0-9][0-9A-Za-z.+_-]{0,127}')
_NAME = re.compile(r'(?:@[a-zA-Z0-9._-]+/)?[a-zA-Z0-9][a-zA-Z0-9._-]{0,213}')

def license_signature(text):
    head=text.strip()
    if head.startswith('DEEPSEEK LICENSE AGREEMENT') and 'Version 1.0' in head[:150]:
        return 'LicenseRef-DeepSeek-Model'
    if 'Permission is hereby granted, free of charge' in head and (head.startswith('MIT License') or head.startswith('Copyright')):
        return 'MIT'
    if head.startswith('Apache License') and 'Version 2.0' in head[:200]:
        return 'Apache-2.0'
    if head.startswith('Mozilla Public License Version 2.0'):
        return 'MPL-2.0'
    if head.startswith('Creative Commons Legal Code') and 'CC0 1.0 Universal' in head[:300]:
        return 'CC0-1.0'
    return None

def _pin(pins, ecosystem, name, version):
    if not isinstance(name,str) or not isinstance(version,str) or not _NAME.fullmatch(name) or not _VERSION.fullmatch(version):
        return False
    if ecosystem=='PyPI':
        name=re.sub(r'[-_.]+','-',name).lower()
    pins.add((ecosystem,name,version))
    return True

def exact_pins(path,text):
    """Extract exact registry versions only; count unsupported declarations."""
    name=PurePosixPath(path).name.lower()
    pins=set(); unresolved=0
    if name.startswith('requirements') and name.endswith('.txt'):
        for line in text.splitlines():
            line=line.strip()
            if not line or line.startswith('#'): continue
            m=re.fullmatch(r'([A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[A-Za-z0-9_,.-]+\])?\s*==\s*([0-9][0-9A-Za-z.+_-]*)\s*(?:#.*)?',line)
            if not m or not _pin(pins,'PyPI',*m.groups()): unresolved+=1
    elif name in ('cargo.lock','uv.lock'):
        eco='crates.io' if name=='cargo.lock' else 'PyPI'
        for block in re.split(r'^\[\[package\]\]\s*$',text,flags=re.M)[1:]:
            header=block.split('\n[',1)[0]
            n=re.search(r'^name\s*=\s*"([^"]+)"\s*$',header,re.M)
            v=re.search(r'^version\s*=\s*"([^"]+)"\s*$',header,re.M)
            registry=('source = "registry+https://github.com/rust-lang/crates.io-index"' in header if eco=='crates.io' else bool(re.search(r'^source\s*=\s*\{\s*registry\s*=\s*"https://pypi.org/simple/?"\s*\}',header,re.M)))
            if not registry or not n or not v or not _pin(pins,eco,n[1],v[1]): unresolved+=1
    elif name=='pnpm-lock.yaml':
        if not re.search(r"^lockfileVersion:\s*['\"]?9\.0['\"]?\s*$",text,re.M):
            return pins,1
        section=re.search(r'^packages:\s*\n(.*?)(?=^\S|\Z)',text,re.M|re.S)
        if not section: return pins,1
        for line in section[1].splitlines():
            if not re.match(r'^  \S',line): continue
            key=line.strip()
            if not key.endswith(':'): unresolved+=1; continue
            key=key[:-1].strip("'\"")
            n,sep,v=key.rpartition('@')
            if not sep or not _pin(pins,'npm',n,v): unresolved+=1
    elif name=='package-lock.json':
        doc=json.loads(text)
        if doc.get('lockfileVersion') not in (2,3) or not isinstance(doc.get('packages'),dict): return pins,1
        for p,record in doc['packages'].items():
            if not p: continue
            n=record.get('name',p.rsplit('node_modules/',1)[-1])
            if record.get('link') or not str(record.get('resolved','')).startswith('https://registry.npmjs.org/') or not _pin(pins,'npm',n,record.get('version')):
                unresolved+=1
    else:
        return pins,1
    return pins,unresolved

def summarize(repositories,packages):
    return {'repositories':len(repositories),
            'repository_trees_fetched':sum(r['status']=='fetched' for r in repositories),
            'files_fetched':sum(f['status']=='fetched' for r in repositories for f in r['files']),
            'files_unavailable':sum(f['status']!='fetched' for r in repositories for f in r['files']),
            'packages':len(packages),
            'scanned_packages':sum(p['status']=='scanned' for p in packages),
            'unscanned_packages':sum(p['status']!='scanned' for p in packages),
            'vulnerable_packages':sum(p['status']=='scanned' and bool(p['vulnerabilities']) for p in packages)}
