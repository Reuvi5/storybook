"""The inspector call: right model, a reasoning setting the model accepts, and a fallback if it refuses."""
import json
from types import SimpleNamespace

from storybook.making import ai


class FakeClient:
    def __init__(self, refuse_effort=False):
        self.calls, self.refuse = [], refuse_effort
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **kw):
        self.calls.append(kw)
        if self.refuse and "reasoning_effort" in kw:
            raise ValueError("Unsupported value: 'reasoning_effort'")
        msg = SimpleNamespace(content=json.dumps({"ok": True}))
        return SimpleNamespace(choices=[SimpleNamespace(message=msg)],
                               usage=SimpleNamespace(prompt_tokens=1000, completion_tokens=100))


def test_uses_a_current_model_and_effort(monkeypatch):
    fake = FakeClient()
    monkeypatch.setattr(ai, "client", lambda: fake)
    assert ai.ask_json("hi") == {"ok": True}
    assert fake.calls[0]["model"] == ai.VISION_MODEL != "gpt-5-mini"
    assert fake.calls[0]["reasoning_effort"] in ("none", "low", "medium", "high")


def test_falls_back_when_effort_refused(monkeypatch):
    fake = FakeClient(refuse_effort=True)
    monkeypatch.setattr(ai, "client", lambda: fake)
    assert ai.ask_json("hi") == {"ok": True}
    assert len(fake.calls) == 2 and "reasoning_effort" not in fake.calls[1]
