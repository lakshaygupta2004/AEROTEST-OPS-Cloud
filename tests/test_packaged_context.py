"""Project context contract. Intercept inference before provider or persistence."""
import json
from pathlib import Path
from unittest.mock import patch
import pytest

@pytest.mark.parametrize("mode", ["project", "general"])
def test_project_document(mode):
    with patch("dotenv.load_dotenv", return_value=False):
        from backend import intelligence as ai
    root = Path(__file__).resolve().parents[1]
    assert ai.ROOT.resolve() == root
    document = (root / "MASTER_PRD.md").read_text(encoding="utf8")
    assert document.startswith("# AEROTEST OPS") and len(document) > 3500
    record = dict(chat=[], usage=[dict(model="offline",total=0)],
                  automation=dict(revision=3,hash="reviewed",body=dict(files={"owner-scope.json":"private-reference"})))
    with patch.object(ai,"ask",return_value={"content":"Local reply"}) as ask, patch.object(ai,"save"), patch.object(ai,"client",side_effect=AssertionError):
        reply = ai.chat(record,dict(message="Review project",mode=mode,context_chips=["automation"]))
        assert ask.call_count == 1
        ctx = ask.call_args.args[3]["context"]
        assert ctx == ({"project":document[:3500],"automation":{"revision":3,"hash":"reviewed"}} if mode=="project" else {})
        assert "private-reference" not in json.dumps(ctx)
        assert reply["content"] == "Local reply" and reply["actions"] == []
