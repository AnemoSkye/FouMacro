"""The self-check that comes with the program."""
from foumacro.__main__ import check


def test_the_self_check_names_what_is_broken(tmp_path, monkeypatch):
    import foumacro.vision.templates as t
    monkeypatch.setattr(t.Matcher, "load", lambda self, name: None)
    out = tmp_path / "check.txt"
    assert check(out) >= 1
    text = out.read_text(encoding="utf-8")
    assert "pictures: NOT OK" in text and "pictures" in text.splitlines()[-1] and "window: ok" in text
