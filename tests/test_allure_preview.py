import base64
from backend.api import _allure_preview


def test_unrecognized_viewers_are_unchanged():
    raw = b"window.localStorage.getItem(t.storageKey())"
    for encoded in ("?", "", base64.b64encode(raw).decode("ascii")):
        markup = '<script src="data:text/javascript;base64,' + encoded + '"></script>'
        assert _allure_preview(markup) == markup
    assert _allure_preview("<main>Report</main>") == "<main>Report</main>"
