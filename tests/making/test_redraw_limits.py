"""Redraws stop at the time limit, and the inspector is told the measuring grid isn't part of the art."""
import time

from storybook.making import ai, assets


def test_no_redraw_after_the_deadline():
    calls = []
    png, check, tries = assets.draw_checked(
        make=lambda: calls.append(1) or b"img",
        check=lambda img: {"passed": False, "score": 6},
        label="t", deadline=time.time() - 1)
    assert len(calls) == 1 and tries == 1 and png == b"img"   # kept the only drawing


def test_redraws_before_the_deadline():
    calls = []
    assets.draw_checked(make=lambda: calls.append(1) or b"img",
                        check=lambda img: {"passed": False, "score": 6},
                        label="t", deadline=time.time() + 60)
    assert len(calls) == assets.MAX_TRIES


def test_inspector_is_told_to_ignore_the_grid(monkeypatch):
    sent = {}
    monkeypatch.setattr(ai, "ask_json", lambda content, meter=None: sent.setdefault("c", content) and {})
    ai._ask("check this", [])
    assert "grid" in sent["c"][0]["text"] and "NOT part of the artwork" in sent["c"][0]["text"]
