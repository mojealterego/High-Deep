"""Unified immutable-source catalog for official GitHub and Hugging Face releases."""
from dataclasses import dataclass
import json
import re
from pathlib import Path
from .core import Registry

_KINDS = ('models', 'datasets', 'spaces')
_NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,127}')
_SHA = re.compile(r'[0-9a-f]{40}')

@dataclass(frozen=True)
class Catalog:
    github: tuple
    hub: tuple
    @classmethod
    def load(cls, github_path: Path, hub_path: Path):
        github = Registry.load(github_path).rows
        rows = json.loads(hub_path.read_text(encoding='utf-8'))
        if not isinstance(rows, list) or not 1 <= len(rows) <= 10000:
            raise ValueError('Invalid Hugging Face inventory')
        seen = set()
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError('Invalid catalog record')
            kind, ident, rev = row.get('kind'), row.get('id'), row.get('revision')
            if kind not in _KINDS or not isinstance(ident,str) or not ident.startswith('deepseek-ai/'):
                raise ValueError('Invalid source namespace')
            slug = ident.split('/',1)[1]
            if not _NAME.fullmatch(slug) or not isinstance(rev,str) or not _SHA.fullmatch(rev):
                raise ValueError('Invalid source identity or revision')
            key = (kind, ident.casefold())
            if key in seen:
                raise ValueError('Duplicate source')
            seen.add(key)
            remote = 'https://huggingface.co/' + ('' if kind=='models' else kind+'/') + ident
            path = 'upstream/huggingface/' + kind + '/' + slug
            if row.get('url') != remote+'/tree/'+rev or row.get('git_url') != remote or row.get('path') != path:
                raise ValueError('Source location mismatch')
            if not isinstance(row.get('license_tags'),list) or any(not isinstance(t,str) for t in row['license_tags']):
                raise ValueError('Invalid license metadata')
        return cls(tuple(github),tuple(rows))
    def counts(self):
        return {'github':len(self.github),**{kind:sum(x['kind']==kind for x in self.hub) for kind in _KINDS}}
    def resolve(self, kind, ident):
        rows = self.github if kind=='github' else self.hub
        field = 'name' if kind=='github' else 'id'
        for row in rows:
            if row[field]==ident and (kind=='github' or row['kind']==kind):
                return dict(row)
        raise KeyError(ident)
    def search(self, query='', *, kind=None):
        if kind not in (None,'github',*_KINDS) or not isinstance(query,str) or len(query)>256:
            raise ValueError('Invalid search')
        q=query.casefold()
        results=[]
        if kind in (None,'github'):
            results.extend(dict(row,kind='github') for row in self.github if q in row['name'].casefold())
        results.extend(dict(row) for row in self.hub if kind in (None,row['kind']) and q in row['id'].casefold())
        return results
