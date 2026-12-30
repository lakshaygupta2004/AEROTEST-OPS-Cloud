"""HTTP boundary coverage for N6 using an isolated synthetic defect."""
import unittest
from unittest.mock import patch

import test_live as fixtures
from backend import agentlog, db


class DefectReviewFields(unittest.TestCase):
    setUp = fixtures.Live.setUp
    call = fixtures.Live.call

    def seed(self):
        self.r['defects'] = [dict(id='fixture', priority='P2', severity='S3', notes='original')]
        db.save(self.r, 'fixture.defect')
        return self.base + 'defects/fixture'

    def test_malformed_json_enums_are_400_without_mutation_or_incident(self):
        path = self.seed()
        before = db.read(self.r['run_id'])
        with patch.object(agentlog, 'emit', return_value=True) as emit:
            for field in ('priority', 'severity'):
                for bad in (None, False, True, 1, 1.25, [], {}, '', 'P8', 'S0', 'p1', 'S1 '):
                    with self.subTest(field=field, value=repr(bad)):
                        response = self.c.patch(path, headers=self.headers, json={field: bad, 'notes': 'not saved'})
                        self.assertEqual(response.status_code, 400)
                        self.assertNotIn('diagnostic', response.json)
                        self.assertEqual(db.read(self.r['run_id']), before)
            emit.assert_not_called()

    def test_valid_boundaries_and_omission(self):
        path = self.seed()
        for fields in ({'priority': 'P0', 'severity': 'S1'}, {'priority': 'P4'}, {'severity': 'S5'}):
            response = self.c.patch(path, headers=self.headers, json=fields)
            self.assertEqual(response.status_code, 200)
            defect = db.read(self.r['run_id'])['defects'][0]
            self.assertEqual({key: defect[key] for key in fields}, fields)
        self.assertEqual(defect['priority'], 'P4')

    def test_internal_defect_save_error_still_returns_sanitized_500(self):
        path = self.seed()
        before = db.read(self.r['run_id'])
        with patch('backend.api.save', side_effect=TypeError('private fixture text')), patch.object(agentlog, 'emit', return_value=True):
            response = self.c.patch(path, headers=self.headers, json={'priority':'P1'})
        self.assertEqual(response.status_code, 500)
        diagnostic = response.json['diagnostic']
        self.assertEqual(diagnostic['exception_class'], 'TypeError')
        self.assertTrue(diagnostic['correlation'])
        self.assertNotIn('private fixture text', response.get_data(as_text=True))
        self.assertEqual(db.read(self.r['run_id']), before)
