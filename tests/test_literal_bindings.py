import json
import unittest

from pydantic import ValidationError
from isolated_host import app  # Initialize isolated storage before backend imports.
from backend import automation, db, intelligence


class LiteralBindingTests(unittest.TestCase):
    def test_empty_fill_is_literal_not_a_sentinel(self):
        case = dict(id='TC-empty', data=json.dumps({'quantity': ''}), expected='Rejected')
        run = {'documents': {'body': {'cases': [case]}}}
        fill = dict(operation='fill', selector='#quantity', value='/**empty input**/')
        check = dict(operation='expect_text', selector='#result', value='Rejected')
        plan = {'tests': [dict(id=case['id'], actions=[fill, check])]}
        dom = [dict(selector='#quantity'), dict(selector='#result')]
        with self.assertRaisesRegex(db.Problem, 'approved input'):
            automation.validate(run, plan, dom)
        automation.bind_data(run, plan, generate=True)
        self.assertEqual(fill['value'], '')
        self.assertEqual(automation.validate(run, plan, dom), plan)

    def test_empty_assertion_is_still_invalid(self):
        with self.assertRaises(ValidationError):
            intelligence.Action(operation='expect_text', selector='#result', value='')
