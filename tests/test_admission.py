import json, subprocess, sys, tempfile, unittest
from pathlib import Path
from highdeep.admission import Admission, card_license

ROOT=Path('docs/supply-chain')
class AdmissionTests(unittest.TestCase):
    def test_card_license(self):
        self.assertEqual(card_license('---\nlicense: mit\nlicense_name: name\n---\nbody'),{'license':'mit','license_name':'name'})
        self.assertEqual(card_license('body\nlicense: mit'),{})
        self.assertEqual(card_license('---\nlicense: mit\nlicense: apache-2.0\n---\n'),{})
    def test_exact_package_screen(self):
        a=Admission.load(ROOT)
        p=next(p for p in a.packages.values() if p['vulnerabilities'])
        clean=next(p for p in a.packages.values() if not p['vulnerabilities'] and p['status']=='scanned')
        self.assertFalse(a.check_pins([p])['passed'])
        self.assertTrue(a.check_pins([clean])['passed'])
        self.assertFalse(a.check_pins([{'ecosystem':'PyPI','name':'unknown-package','version':'0.0.1'}])['passed'])
        with self.assertRaises(ValueError):a.check_pins([dict(clean,version='>=1')])
        with self.assertRaises(ValueError):a.check_pins([clean,clean])
    def test_source_disposition_complete(self):
        a=Admission.load(ROOT)
        self.assertEqual(len(a.sources),160)
        self.assertTrue(all(x['execution']=='reference_only' for x in a.sources.values()))
        self.assertEqual(len(a.nested['edges']),34)
    def test_cli_denies_affected(self):
        a=Admission.load(ROOT)
        p=next(p for p in a.packages.values() if p['vulnerabilities'])
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)/'pins.json';path.write_text(json.dumps([{k:p[k] for k in ('ecosystem','name','version')}]))
            r=subprocess.run([sys.executable,'-m','highdeep','supply-check','--pins',str(path)],capture_output=True,text=True,timeout=15)
            self.assertEqual(r.returncode,2,r.stderr)
            self.assertFalse(json.loads(r.stdout)['passed'])
    def test_tamper_rejected(self):
        import shutil
        with tempfile.TemporaryDirectory() as t:
            dest=Path(t)/'audit';shutil.copytree(ROOT,dest)
            p=dest/'source-disposition.json';p.write_bytes(p.read_bytes()+b' ')
            with self.assertRaises(ValueError):Admission.load(dest)
    def test_stale_scan_denied(self):
        import datetime
        a=Admission.load(ROOT)
        p=next(p for p in a.packages.values() if not p['vulnerabilities'])
        now=datetime.datetime(2030,1,1,tzinfo=datetime.timezone.utc)
        self.assertFalse(a.check_pins([p],now=now)['passed'])
    def test_gitmodules_reference_only(self):
        import configparser
        c=configparser.ConfigParser(interpolation=None);c.read('.gitmodules')
        self.assertEqual(len(c.sections()),160)
        self.assertTrue(all(c[s].get('update')=='none' for s in c.sections()))
