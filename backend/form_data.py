"""Form data model adapted from leo project/agents/form_test_data.py."""
import hashlib
import json
import math
import re
from pydantic import BaseModel, Field, model_validator

from .db import check, require


def literal(value):
    if isinstance(value, str):
        return value
    return json.dumps(value, allow_nan=False)


def row_data(row):
    if "inputs" in row:
        return json.dumps(row["inputs"], sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return row["value"]


def bind_row(actions,data,expected,link,generate=False):
    require(not any(a["operation"]=="vault_login" for a in actions),"Dataset cases use synthetic inputs only")
    fills=[a for a in actions if a["operation"]=="fill"]
    if link.get("format")=="id-inputs-v1":
        fields={"#"+k:literal(v) for k,v in json.loads(data).items()}
        require(sorted(a["selector"] for a in fills)==sorted(fields),"Fill each reviewed dataset field exactly once")
    else:
        require(len(fills)==1,"Dataset cases need exactly one input")
        require(not link.get("selector") or fills[0]["selector"]==link["selector"],"Use the dataset field")
        fields={fills[0]["selector"]:data}
    require(actions[-1]["operation"]=="expect_text","A final assertion is required")
    for action,value in [(a,fields[a["selector"]]) for a in fills]+[(actions[-1],expected)]:
        if generate:
            action["value"]=value
        require(action["value"]==value,"Edit dataset values in Gate 1")


def reviewed_rows(rows):
    require(isinstance(rows,list) and 1<=len(rows)<=30,"Supply 1 to 30 rows")
    structured=isinstance(rows[0],dict) and "inputs" in rows[0]
    keys={"inputs" if structured else "value", "expected"}
    columns=None
    seen=set()
    clean=[]
    for row in rows:
        require(isinstance(row,dict) and set(row)==keys,"Use the same row format throughout")
        expected=row["expected"]
        require(isinstance(expected,str) and 0<len(expected.strip())<=500,"Check expected")
        inputs=row.get("inputs") if structured else {"value":row["value"]}
        require(isinstance(inputs,dict) and 1<=len(inputs)<=18,"Supply 1 to 18 input columns")
        require(columns is None or columns==inputs.keys(),"Use the same input columns throughout")
        columns=set(inputs)
        for key,v in inputs.items():
            require(isinstance(key,str) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_-]{0,63}",key),"Use simple HTML field IDs")
            require(not re.search(r"password|passphrase|passwd|pwd|secret|token|cookie|authorization|credential|api[-_]?key|private[-_]?key|credit[-_]?card|cvv",key,re.I),"Sensitive field")
            require(isinstance(v,str) or structured and (type(v) in (int,bool) or type(v) is float and math.isfinite(v)),"Use finite scalar inputs")
            text=literal(v)
            require(len(text)<=250 and not any((ord(c)<32 and c not in "\t\r\n") or 0xD800<=ord(c)<=0xDFFF for c in text),"Check input value")
            check(text)
        effective=tuple(sorted((key,literal(value)) for key,value in inputs.items()))
        require(effective not in seen,"Duplicate input")
        seen.add(effective)
        clean.append({**({"inputs":inputs} if structured else {"value":inputs["value"]}),"expected":expected.strip()})
    return check(clean)


class FormCase(BaseModel):
    id: str = Field(min_length=1, max_length=80)
    page: str = Field(min_length=1, max_length=500)
    scenario: str = Field(min_length=1, max_length=500)
    inputs: dict[str, str | int | float | bool] = Field(max_length=30)
    expected_result: str = Field(min_length=1, max_length=1000)
    status: str = "Needs review"


class FormCases(BaseModel):
    cases: list[FormCase] = Field(min_length=1, max_length=30)

    @model_validator(mode="after")
    def unique_ids(self):
        if len({case.id for case in self.cases}) != len(self.cases):
            raise ValueError("Test data case IDs must be unique.")
        return self


def snapshot_digest(snapshot: dict) -> str:
    return hashlib.sha256(json.dumps(snapshot, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
