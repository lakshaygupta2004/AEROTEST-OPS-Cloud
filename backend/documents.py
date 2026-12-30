import csv
import io
import json
import re
import zipfile
from pathlib import Path

import openpyxl
import xlrd
import xlwt
from .db import require, check


def parse(upload):
    from .db import Problem
    try:
        return _parse(upload)
    except (UnicodeError, json.JSONDecodeError, zipfile.BadZipFile, xlrd.XLRDError,
            openpyxl.utils.exceptions.InvalidFileException, csv.Error):
        raise Problem("Invalid or unreadable document") from None


def _parse(upload):
    data = upload.read()
    ext = Path(upload.filename).suffix.lower()
    if ext in (".json",".txt"):
        text = data.decode("utf-8-sig")
        return check(json.loads(text) if ext==".json" else text)
    if ext==".csv":
        rows = list(csv.reader(io.StringIO(data.decode("utf-8-sig"))))
    elif ext==".xlsx":
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            require(sum(x.file_size for x in z.infolist())<8000000,"Spreadsheet too large")
        book = openpyxl.load_workbook(io.BytesIO(data),read_only=True,keep_links=False)
        sheet = book.active
        require((sheet.max_row or 0)<=500 and (sheet.max_column or 0)<=32,"Too many cells")
        # An exported empty string is an inlineStr with value None, unlike an absent cell.
        rows = [tuple("" if cell.value is None and cell.data_type == "inlineStr" else cell.value
                      for cell in row)
                for row in sheet.iter_rows(max_row=sheet.max_row or 500, max_col=sheet.max_column or 32)]
        book.close()
    elif ext==".xls":
        sheet=xlrd.open_workbook(file_contents=data).sheet_by_index(0)
        require(sheet.nrows<=500 and sheet.ncols<=32,"Too many cells")
        rows=[sheet.row_values(i) for i in range(sheet.nrows)]
    else:
        require(False,"Unsupported format")
    require(1<len(rows)<=500,"Expected header and records")
    require(len(rows[0])<=32 and all(isinstance(k,str) and k.strip() for k in rows[0])
            and len(set(rows[0]))==len(rows[0]),"Expected distinct column names")
    cases=[]
    for row in rows[1:]:
        if any(v is not None and v!="" for v in row):
            require(len(row)==len(rows[0]),"Each row must match the header width")
            record=dict(zip(rows[0],row,strict=True))
            if not record.get("assertion_review"):
                record.pop("assertion_review",None)
            if isinstance(record.get("steps"),str):
                record["steps"]=record["steps"].splitlines()
            if "assertions" in record:
                raw=record.pop("assertions")
                if raw not in (None,""):
                    require(isinstance(raw,str) and raw.lstrip().startswith("["),"Expected an array of reviewed checks")
                    record["assertions"]=json.loads(raw)
                    require(isinstance(record["assertions"],list) and record["assertions"],"Empty assertion list")
            cases.append(record)
    return check({"cases":cases})


def export(body,fmt):
    if fmt=="json":
        return json.dumps(body,indent=2).encode()
    require(fmt in ("csv","xls","xlsx"),"Unsupported format")
    columns=list(dict.fromkeys(k for case in body["cases"] for k in case))
    rows=[columns]
    for case in body["cases"]:
        values=[]
        for key in columns:
            value=case.get(key) or ""
            if key=="assertions" and value:
                value=json.dumps(value,ensure_ascii=False,separators=(",",":"))
                require(len(value.encode("utf-16-le"))<=65534,"Use JSON export for long assertion lists")
            elif key=="steps" and isinstance(value,list):
                value="\n".join(value)
            values.append(value)
        # A literal negative decimal cannot contain a spreadsheet expression.
        # Keep all other formula prefixes escaped, including leading whitespace.
        rows.append(["'" + v if v.lstrip().startswith(("=", "+", "-", "@"))
                     and not re.fullmatch(r"-[0-9]+(?:[.][0-9]+)?", v)
                     else v for v in values])
    if fmt=="csv":
        out=io.StringIO()
        csv.writer(out).writerows(rows)
        return out.getvalue().encode("utf-8-sig")
    out=io.BytesIO()
    if fmt=="xlsx":
        book=openpyxl.Workbook()
        for row in rows:
            book.active.append(row)
    else:
        book=xlwt.Workbook()
        sheet=book.add_sheet("Cases")
        for i,row in enumerate(rows):
            for j,value in enumerate(row):
                sheet.write(i,j,value)
    book.save(out)
    return out.getvalue()
