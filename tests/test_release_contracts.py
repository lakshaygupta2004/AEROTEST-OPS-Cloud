from copy import deepcopy
from unittest.mock import patch
import pytest
from backend import assertions,automation,db

def test_reused_design_is_immutable_and_unresolved_stays_blocked():
    original={'cases':[{'id':'Example','expected':'Business result','requirement':'Review outcome'}]}
    before=deepcopy(original)
    draft=assertions.generated_design(original,'Review outcome')
    assert original==before and draft['cases'][0]['expected_ui_text']==''
    with pytest.raises(assertions.UnresolvedAssertion):
        assertions.reviewed_literals({},draft['cases'])

def test_collection_can_be_checked_but_never_clicked():
    spec={'kind':'count','target':'Items','value':'2'}
    run={'documents':{'body':{'cases':[{'id':'Example','assertions':[spec]}]}}}
    check=dict(operation='assert_ui',selector='.items',value='1')
    test=dict(id='Example',actions=[check])
    dom=[dict(selector='.items',collection=True)]
    automation.validate(run,dict(tests=[test]),dom)
    test['actions'].insert(0,dict(operation='click',selector='.items',value='-'))
    with pytest.raises(db.Problem,match='Collections are read-only'):
        automation.validate(run,dict(tests=[test]),dom)

def test_external_evidence_blocked_before_discovery():
    spec=dict(kind='evidence',target='Current step',dependency='Independent approved store')
    run={'documents':{'body':{'cases':[{'id':'Example','assertions':[spec]}]}}}
    with patch.object(automation,'inspect') as inspect,pytest.raises(db.Problem,match='dependency'):
        automation.generate(run)
    inspect.assert_not_called()

@pytest.mark.parametrize('fmt',['json','xlsx','xls','csv'])
def test_assertion_roundtrip(fmt):
    import io
    from backend import documents
    cases=[dict(id='First',steps=['Check'],assertions=[dict(kind='range',target='Current amounts',value='1',upper='10'),dict(kind='visible',target='Result')]),dict(id='Second',steps=['Review'])]
    body={'cases':cases}
    upload=io.BytesIO(documents.export(body,fmt))
    upload.filename='review.'+fmt
    assert documents.parse(upload)==body
