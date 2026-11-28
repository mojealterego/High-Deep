import json, tempfile, unittest
from pathlib import Path
from highdeep.catalog import Catalog

class CatalogTests(unittest.TestCase):
    def test_combined(self):
        c=Catalog.load(Path('inventory.json'),Path('hf-inventory.json'))
        self.assertEqual(c.counts(),{'github':47,'models':106,'datasets':2,'spaces':5})
        self.assertEqual(c.resolve('models','deepseek-ai/DeepSeek-V4.1-Flash-1017')['revision'],'08c8657f02291e11b6f6b63e0e16014f8e748518')
    def test_duplicate_rejected(self):
        rows=json.loads(Path('hf-inventory.json').read_text())
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'hf.json'; p.write_text(json.dumps(rows+[rows[0]]))
            with self.assertRaises(ValueError): Catalog.load(Path('inventory.json'),p)
    def test_foreign_namespace_rejected(self):
        rows=json.loads(Path('hf-inventory.json').read_text()); rows[0]['id']='other/model'
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'hf.json'; p.write_text(json.dumps(rows))
            with self.assertRaises(ValueError): Catalog.load(Path('inventory.json'),p)
    def test_unknown(self):
        c=Catalog.load(Path('inventory.json'),Path('hf-inventory.json'))
        with self.assertRaises(KeyError): c.resolve('models','deepseek-ai/unknown')
    def test_source_manifest_integrity(self):
        import hashlib
        root=Path('vendor/hf/DeepSeek-V4.1-Flash-1017')
        manifest=json.loads((root/'SOURCE-MANIFEST.json').read_text())
        c=Catalog.load(Path('inventory.json'),Path('hf-inventory.json'))
        self.assertEqual(c.resolve('models',manifest['repo'])['revision'],manifest['revision'])
        self.assertIn('LICENSE',[x['path'] for x in manifest['files']])
        for entry in manifest['files']:
            data=(root/entry['path']).read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(),entry['sha256'])
            self.assertEqual(hashlib.sha1(('blob '+str(len(data))+'\0').encode()+data).hexdigest(),entry['git_blob'])
    def test_hub_gitmodules(self):
        import configparser
        parser=configparser.ConfigParser(); parser.read('.gitmodules')
        c=Catalog.load(Path('inventory.json'),Path('hf-inventory.json'))
        for row in c.hub:
            section=parser['submodule "'+row['path']+'"']
            self.assertEqual(section['url'],row['git_url'])
            self.assertEqual(section['update'],'none')
