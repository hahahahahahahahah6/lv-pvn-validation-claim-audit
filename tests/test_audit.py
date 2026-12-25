import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from lv_pvn_validation_claim_audit.audit import audit, claims, evidence, prose


class AuditTests(unittest.TestCase):
    def test_claims(self):
        for subject in ('Latvian PVN', 'Latvia PVN', 'Latvian VAT', 'lv.pvn'):
            with self.subTest(subject=subject):
                self.assertEqual(claims('We validate ' + subject), (True, False))
                self.assertEqual(claims(subject + ' is verified'), (True, False))
                self.assertEqual(claims('We do not check ' + subject), (False, True))
        for text in ('We validate PVN', 'We check VAT number', 'We verify Luxembourg TVA'):
            self.assertEqual(claims(text), (False, False))
        self.assertEqual(claims(prose('```python\nvalidate Latvian PVN\n```\n~~~\ncheck lv.pvn\n~~~')), (False, False))

    def test_evidence(self):
        for func in ('validate', 'is_valid'):
            for source in (f'import stdnum.lv.pvn\nstdnum.lv.pvn.{func}(x)', f'import stdnum.lv.pvn as c\nc.{func}(x)', f'from stdnum.lv import pvn as c\nc.{func}(x)', f'from stdnum.lv.pvn import {func} as v\nv(x)'):
                self.assertTrue(evidence(source), source)
        for source in ('validate_latvian_pvn(x)', 'is_valid_lv_pvn(x)', 'check_latvian_vat(x)', 'verify_latvia_pvn(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.lv.pvn import validate as v\nv = other\nv(x)', 'from stdnum.lv import pvn as c\nc = other\nc.validate(x)', 'validate_lv_pvn = other\nvalidate_lv_pvn(x)', 'broken !', 'from stdnum.lv import pvn\npvn.compact(x)', 'from stdnum.lv import pvn\npvn.checksum(x)', 'from stdnum.lv import pvn\npvn.calc_check_digit_pers(x)', 'from stdnum.lv import pvn\npvn.get_birth_date(x)'):
            self.assertFalse(evidence(source), source)
        for module in ('stdnum.lu.tva', 'stdnum.lt.pvm', 'stdnum.luhn', 'stdnum.vatin'):
            package, name = module.rsplit('.', 1)
            for source in (f'import {module}\n{module}.validate(x)', f'import {module} as c\nc.is_valid(x)', f'from {module} import validate as validate_latvian_pvn\nvalidate_latvian_pvn(x)', f'from {package} import {name} as c\nc.validate(x)'):
                self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate Latvian PVN.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.lv.pvn import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'lv_pvn_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-lv-pvn-validation-claim-false'
            self.assertEqual(run().returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'README.md').write_text('It does not validate Latvian PVN.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            (root / 'app.py').write_text('from stdnum.lv.pvn import is_valid\nis_valid(x)\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-lv-pvn-validation-claim-false')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'README.md').write_text('We check VAT number.\n')
            self.assertFalse(audit(root)['findings'])
            self.assertEqual(run('--bad').returncode, 2)
            self.assertEqual(subprocess.run(cmd[:-1] + [str(root / 'missing')], env=env, capture_output=True).returncode, 2)

    def test_self_audit_and_version(self):
        self.assertFalse(audit(ROOT)['findings'])
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
        result = subprocess.run([sys.executable, '-m', 'lv_pvn_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))
        for args in (['audit', str(ROOT)], [str(ROOT)]):
            result = subprocess.run([sys.executable, '-m', 'lv_pvn_validation_claim_audit'] + args, env=env, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_interface(self):
        from stdnum.lv import pvn
        for name in ('compact', 'checksum', 'calc_check_digit_pers', 'get_birth_date', 'validate', 'is_valid'):
            self.assertTrue(callable(getattr(pvn, name)))
        for name in ('format', 'calc_check_digit', 'calc_check_digits', 'info', 'split', 'mask', 'get_type', 'convert', 'to_vat'):
            self.assertFalse(hasattr(pvn, name), name)

    def test_compact_and_helpers(self):
        import datetime
        from stdnum.lv import pvn
        from stdnum.exceptions import InvalidComponent
        for value, expected in (('40003521600', '40003521600'), ('LV 4000 3521 600', '40003521600'), ('lv40003521600', '40003521600'), ('LV-4000-3521-600', '40003521600'), ('LVLV40003521600', 'LV40003521600'), ('LV', ''), ('', ''), ('4000_3521600', '4000_3521600'), ('4000.3521600', '4000.3521600'), ('4000:3521600', '4000:3521600'), ('+40003521600', '+40003521600'), ('4000/3521600', '4000/3521600'), ('4000\t3521600', '4000\t3521600'), ('40003521600LV', '40003521600LV'), ('\uff2c\uff36' + '40003521600', '\uff2c\uff36' + '40003521600'), ('\uff14\uff10\uff10\uff10\uff13\uff15\uff12\uff11\uff16\uff10\uff10', '40003521600')):
            self.assertEqual(pvn.compact(value), expected)
        self.assertEqual(pvn.checksum('40003521600'), 3)
        self.assertEqual(pvn.checksum(''), 0)
        with self.assertRaises(ValueError):
            pvn.checksum('abc')
        for value, expected in (('1611751999', '7'), ('3286730067', '9'), ('', '1')):
            self.assertEqual(pvn.calc_check_digit_pers(value), expected)
        with self.assertRaises(ValueError):
            pvn.calc_check_digit_pers('abc')
        self.assertEqual(pvn.get_birth_date('161175-19997'), datetime.date(1975, 11, 16))
        for value in ('16137519997', '40003521600', '32867300679'):
            with self.assertRaises(InvalidComponent):
                pvn.get_birth_date(value)

    def test_valid_and_errors(self):
        from stdnum.lv import pvn
        from stdnum.exceptions import InvalidChecksum, InvalidComponent, InvalidFormat, InvalidLength
        for value, expected in (('40003521600', '40003521600'), ('LV 4000 3521 600', '40003521600'), ('lv40003521600', '40003521600'), ('161175-19997', '16117519997'), ('328673-00679', '32867300679'), ('\t40003521600\t', '40003521600'), ('40003521600\n', '40003521600'), ('\uff14\uff10\uff10\uff10\uff13\uff15\uff12\uff11\uff16\uff10\uff10', '40003521600')):
            self.assertEqual(pvn.validate(value), expected)
            self.assertTrue(pvn.is_valid(value))
        for error, values in ((InvalidFormat, ('', 'LV', '12a', '4000352160a', '4000_3521600', '4000.3521600', '4000:3521600', '+40003521600', '4000/3521600', '4000\t3521600', 'LVLV40003521600', '40003521600LV', '\uff2c\uff36' + '40003521600')), (InvalidLength, ('4000352160', '400035216000', 'LV4000352160')), (InvalidChecksum, ('40003521601', '328673-00677')), (InvalidComponent, ('161375-19997', '30003521600'))):
            for value in values:
                with self.subTest(value=value):
                    with self.assertRaises(error):
                        pvn.validate(value)
                    self.assertFalse(pvn.is_valid(value))
