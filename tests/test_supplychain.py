import unittest
from highdeep.supplychain import license_signature, exact_pins, summarize

class SupplyChainTests(unittest.TestCase):
    def test_license_signatures(self):
        self.assertEqual(license_signature('MIT License\nPermission is hereby granted, free of charge'),'MIT')
        self.assertEqual(license_signature('DEEPSEEK LICENSE AGREEMENT\nVersion 1.0'),'LicenseRef-DeepSeek-Model')
        self.assertIsNone(license_signature(''))
        self.assertIsNone(license_signature('MIT mentioned in a note'))
    def test_requirements_exact_only(self):
        pins,unresolved=exact_pins('requirements.txt','Torch==2.0.1\nfoo>=1\n# comment\n-r other.txt\nbar==2.*\n')
        self.assertEqual(pins,{('PyPI','torch','2.0.1')})
        self.assertEqual(unresolved,3)
    def test_cargo(self):
        s='[[package]]\nname = "foo"\nversion = "1.2.3"\nsource = "registry+https://github.com/rust-lang/crates.io-index"\n[[package]]\nname = "local"\nversion = "1.0.0"\n'
        self.assertEqual(exact_pins('Cargo.lock',s),({('crates.io','foo','1.2.3')},1))
    def test_pnpm(self):
        s="lockfileVersion: '9.0'\npackages:\n  '@scope/foo@1.2.3':\n    resolution: {}\n  bar@2.0.0:\n    resolution: {}\nsnapshots:\n  nope@3.0.0:\n"
        self.assertEqual(exact_pins('pnpm-lock.yaml',s),({('npm','@scope/foo','1.2.3'),('npm','bar','2.0.0')},0))
    def test_npm(self):
        s='{"lockfileVersion":3,"packages":{"":{"name":"root","version":"1.0.0"},"node_modules/foo":{"version":"1.2.3","resolved":"https://registry.npmjs.org/foo/-/foo-1.2.3.tgz"},"node_modules/local":{"link":true}}}'
        self.assertEqual(exact_pins('package-lock.json',s),({('npm','foo','1.2.3')},1))
    def test_summary_missing_is_not_clear(self):
        r=summarize([{'status':'fetched','files':[{'status':'fetched'}]}],[{'status':'unavailable','vulnerabilities':[]}])
        self.assertEqual(r['unscanned_packages'],1)
        self.assertEqual(r['vulnerable_packages'],0)
