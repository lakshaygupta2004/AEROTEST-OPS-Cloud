"""R2 fixture schema checks. Negative cases use records only; no alternate ZIPs."""
from pathlib import Path
import unittest
from zipfile import ZipFile

from release.final_readiness import verify_report as verifier


FIXTURE = (Path(__file__).resolve().parents[1] / 'release' / 'n4_v2' /
           'SANITIZED-SYNTHETIC-DUAL-NATIVE-N4-20261226.zip')
SHA256 = 'efc11ff343b10230b22c071efe61c489fc591d60fa4eab9963026516cca99da6'


class FinalInventory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with ZipFile(FIXTURE) as archive:
            cls.names = set(archive.namelist())
            cls.members = verifier.load(archive.read('manifest.json'))['members']
            cls.images = {k: archive.read(k + '.png') for k in verifier.IDS}
            cls.diagnostics = {k: verifier.load(archive.read(k + '.png.json')) for k in verifier.IDS}

    def test_complete_fixture(self):
        self.assertEqual(verifier.verify(FIXTURE, SHA256), 24)

    def test_inventory_missing_or_substituted(self):
        for name in self.members:
            remaining = set(self.members) - {name}
            for replacement in (set(), {name + '.other'}):
                names = remaining | replacement
                with self.subTest(member=name, replacement=replacement), self.assertRaisesRegex(ValueError, 'Archive inventory'):
                    verifier.check_inventory(names | {'manifest.json'}, dict.fromkeys(names))

    def test_extra_or_missing_archive_member(self):
        for names in (self.names | {'notes.txt'}, self.names - {'manifest.json'}):
            with self.assertRaisesRegex(ValueError, 'Archive inventory'):
                verifier.check_inventory(names, self.members)

    def test_manifest_inventory_independent_of_archive(self):
        names = set(self.members)
        for keys in (names - {'extent.html'}, names | {'manifest.json'}, (names - {'extent.html'}) | {'view.html'}):
            with self.assertRaisesRegex(ValueError, 'Manifest inventory'):
                verifier.check_inventory(self.names, dict.fromkeys(keys))

    def test_diagnostics_bound_to_each_case_and_outcome(self):
        for case, record in self.diagnostics.items():
            image = self.images[case]
            verifier.check_case_evidence(case, image, record)
            other = next(v for k, v in self.diagnostics.items() if k != case)
            for field in ('test', 'expected', 'actual'):
                for bad in (dict(record, **{field: other[field]}), {k: v for k, v in record.items() if k != field}):
                    with self.subTest(case=case, field=field), self.assertRaisesRegex(ValueError, 'diagnostic'):
                        verifier.check_case_evidence(case, image, bad)

    def test_image_signature_dimensions_and_format(self):
        for case, image in self.images.items():
            for index, reason in ((0, 'signature'), (19, 'header'), (23, 'header'), (24, 'header'), (25, 'header')):
                bad = bytearray(image)
                bad[index] ^= 1
                with self.subTest(case=case, index=index), self.assertRaisesRegex(ValueError, reason):
                    verifier.check_case_evidence(case, bad, self.diagnostics[case])
