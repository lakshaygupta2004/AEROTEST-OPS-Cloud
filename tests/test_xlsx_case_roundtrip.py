import io
import unittest

import openpyxl
from pydantic import ValidationError
from werkzeug.datastructures import FileStorage

from backend import documents
from backend.intelligence import Design


class XlsxCaseRoundtripTests(unittest.TestCase):
    def setUp(self):
        self.case = dict(id="QEMPTY", title="Manual empty quantity", requirement="Reject empty quantity",
                         scenario="Quantity boundary", preconditions="Manual synthetic fixture",
                         steps=["Clear quantity", "Observe validation"], data="", expected="Rejected",
                         suite="Sanity", technique="Boundary", priority="P1", severity="S2")
        self.body = {"cases": [self.case, dict(self.case, id="QONE", data="1")]}
        self.xlsx = documents.export(self.body, "xlsx")

    def parse(self, content):
        return documents.parse(FileStorage(io.BytesIO(content), filename="manual.xlsx"))

    def test_unchanged_export_preserves_empty_string_and_other_fields(self):
        self.assertEqual(Design.model_validate(self.parse(self.xlsx)).model_dump(), self.body)

    def test_absent_cells_and_required_columns_remain_invalid(self):
        for field, remove_column in (("data", False), ("expected", False), ("data", True)):
            with self.subTest(field=field, remove_column=remove_column):
                book = openpyxl.load_workbook(io.BytesIO(self.xlsx))
                col = [c.value for c in book.active[1]].index(field) + 1
                if remove_column:
                    book.active.delete_cols(col)
                else:
                    del book.active[book.active.cell(2, col).coordinate]
                output = io.BytesIO()
                book.save(output)
                book.close()
                with self.assertRaises(ValidationError) as error:
                    Design.model_validate(self.parse(output.getvalue()))
                self.assertIn(("cases", 0, field), [e["loc"] for e in error.exception.errors()])

    def test_negative_numbers_survive_without_enabling_formulas(self):
        numeric = ["-1", "-0.5", "-001", "-0"]
        formulas = ["-1+2", "-2E3", "+3", "=1", "@A1", "  -3+1", "-1\n=2"]
        body = {"cases": [dict(self.case, data=v) for v in numeric + formulas]}
        for ext in ("csv", "xls", "xlsx"):
            with self.subTest(ext=ext):
                upload = FileStorage(io.BytesIO(documents.export(body, ext)), filename="cases." + ext)
                values = [c["data"] for c in documents.parse(upload)["cases"]]
                self.assertEqual(values, numeric + ["'" + v for v in formulas])
