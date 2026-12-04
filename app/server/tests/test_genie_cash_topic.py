"""Ask Genie on the cash pages routes to the industry's Cash Flow Forecasting space."""
from __future__ import annotations

import pathlib
import sys
from types import SimpleNamespace
from unittest import mock

_APP = pathlib.Path(__file__).resolve().parents[2]
if str(_APP) not in sys.path:
    sys.path.insert(0, str(_APP))

from server import config  # noqa: E402
from server.routes import genie  # noqa: E402


def _msg():
    return SimpleNamespace(error=None, attachments=[], conversation_id="c1", message_id="m1")


def test_cash_topic_uses_the_industry_cash_space(monkeypatch):
    monkeypatch.setenv("GENIE_SPACE_ID_CONSUMER", "close-space")
    monkeypatch.setenv("GENIE_CASH_SPACE_ID_CONSUMER", "cash-space")
    config.set_current_industry("consumer")
    assert config.genie_space_id() == "close-space"
    assert config.genie_space_id(topic="cash") == "cash-space"
    with mock.patch.object(genie, "_call_genie", return_value=_msg()) as call:
        genie.start_conversation(genie.AskIn(content="When is cash tightest?", topic="cash"))
        genie.follow_up("c1", genie.AskIn(content="And in W5?", topic="cash"))
        genie.start_conversation(genie.AskIn(content="Net income by region?"))
    spaces = [c.args[1] for c in call.call_args_list]
    assert spaces == ["cash-space", "cash-space", "close-space"]
    out = genie.suggestions(topic="cash")
    assert out["topic"] == "cash" and out["questions"] == genie.CASH_SUGGESTIONS


def test_cash_topic_falls_back_to_the_close_space_when_unset(monkeypatch):
    monkeypatch.setenv("GENIE_SPACE_ID_ENERGY", "energy-close")
    monkeypatch.delenv("GENIE_CASH_SPACE_ID_ENERGY", raising=False)
    config.set_current_industry("energy")
    assert config.genie_space_id(topic="cash") == "energy-close"
    out = genie.suggestions(topic="cash")
    assert out["topic"] is None and out["questions"] != genie.CASH_SUGGESTIONS
