"""The audit trail must actually run — it is what the ATO halt was traded for.

`app/ai/egress_log.py` is append-only, content-free by construction, and
thoroughly tested. Until 2026-09-22 **nothing in the application ever
reached it**: `attach_sink` had no caller, `record_refusal` had no
caller, and `GatewayClient` recorded only when handed an
`EgressContext` that `select_client` never supplied. The module was a
design, not a fact.

That was tolerable while the registry's ATO fields halted every remote
call. It stopped being tolerable the moment the operator downgraded
those fields to advisories, because the control given up was traded for
a log that did not exist. These tests exist so the trade cannot quietly
come undone: if the wiring is removed, the loosened gate is left
guarding nothing and this file goes red.

The tests assert the two properties that make the trade sound:

* a **refusal** is recorded, because a trail holding only successes
  cannot distinguish a control that fired from one never exercised; and
* a record reaches **disk**, because an in-memory trail dies with the
  process and evidences nothing afterwards.
"""

from __future__ import annotations

import json
import pathlib
import sys
import tempfile

import pytest

from app.ai.base import CuiViolationError
from app.ai.egress_log import (
    EgressContext,
    EgressLog,
    Outcome,
    default_log,
    egress_log_path,
)
from app.ai.router import select_client

_GOOD_KEY = "sk-live-abcdef123456"


@pytest.fixture()
def log() -> EgressLog:
    return EgressLog()


# ---------------------------------------------------------------------------
# refusals
# ---------------------------------------------------------------------------


def test_a_blocked_transmission_is_recorded(log: EgressLog):
    """Positive evidence the gate fired. The most useful line in the file."""
    context = EgressContext(log=log, session_id="sess-1", classification="secret")

    with pytest.raises(CuiViolationError):
        select_client(
            "secret",
            gateway_id="nasa-fast-luna",
            operator_attested=True,
            api_key=_GOOD_KEY,
            model="claude-opus-5-itar",
            egress=context,
        )

    assert len(log) == 1
    record = next(iter(log))
    assert record.outcome is Outcome.REFUSED
    assert record.gateway_id == "nasa-fast-luna"
    assert record.session_id == "sess-1"
    assert record.refusal_reason


def test_a_missing_model_is_recorded_as_a_refusal(log: EgressLog):
    context = EgressContext(log=log, session_id="sess-2", classification="cui")

    with pytest.raises(CuiViolationError):
        select_client(
            "cui",
            gateway_id="nasa-fast-luna",
            operator_attested=True,
            api_key=_GOOD_KEY,
            model="",
            egress=context,
        )

    assert len(log) == 1
    assert next(iter(log)).outcome is Outcome.REFUSED


def test_refusals_are_recorded_at_the_gate_not_the_call_site(log: EgressLog):
    """Every refusing branch of select_client reaches the log.

    Asserted as a property of the gate rather than per-route, because a
    trail that depends on each caller remembering has gaps exactly
    where somebody was in a hurry.
    """
    context = EgressContext(log=log, session_id="sess-3", classification="unclassified")

    # The CUI-safe-mode branch, which does not involve a gateway at all.
    with pytest.raises(CuiViolationError):
        select_client("unclassified", egress=context)

    assert len(log) == 1
    assert next(iter(log)).outcome is Outcome.REFUSED


def test_nothing_is_recorded_without_a_context(log: EgressLog):
    """No silent global. A caller that supplies no context logs nowhere."""
    with pytest.raises(CuiViolationError):
        select_client("unclassified")
    assert len(log) == 0


# ---------------------------------------------------------------------------
# the client carries the context
# ---------------------------------------------------------------------------


def test_a_resolved_gateway_client_is_given_the_context(log: EgressLog):
    """Without this the successful path records nothing at all."""
    context = EgressContext(log=log, session_id="sess-4", classification="cui")
    client = select_client(
        "cui",
        gateway_id="nasa-fast-luna",
        operator_attested=True,
        api_key=_GOOD_KEY,
        model="claude-opus-5-itar",
        egress=context,
    )
    assert client._egress is context


# ---------------------------------------------------------------------------
# durability
# ---------------------------------------------------------------------------


def test_the_sink_path_is_configurable(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("EGRESS_LOG_PATH", str(tmp_path / "trail.jsonl"))
    assert egress_log_path() == tmp_path / "trail.jsonl"


def _default_path(monkeypatch: pytest.MonkeyPatch, platform: str) -> pathlib.Path:
    monkeypatch.delenv("EGRESS_LOG_PATH", raising=False)
    monkeypatch.setattr(sys, "platform", platform)
    return egress_log_path()


def test_the_default_place_on_windows_is_the_users_local_data(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
):
    """The temporary folder there is numbered by session and ends with it.

    Seen on the workstation 2026-12-23: the trail was in ``Temp\\3``. The
    trail is what the ATO halt was traded for, so its default place has to
    be there tomorrow.
    """
    local = tmp_path / "AppData" / "Local"
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    monkeypatch.setenv("TEMP", str(local / "Temp" / "3"))
    path = _default_path(monkeypatch, "win32")
    assert path == local / "AnalystAI-Log" / "ai-transactions.jsonl"


@pytest.mark.parametrize("value", [None, "", "not/absolute"])
def test_windows_without_that_variable_uses_the_same_folder_of_the_profile(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch, value: str | None
):
    monkeypatch.setattr(pathlib.Path, "home", lambda: tmp_path)
    if value is None:
        monkeypatch.delenv("LOCALAPPDATA", raising=False)
    else:
        monkeypatch.setenv("LOCALAPPDATA", value)
    path = _default_path(monkeypatch, "win32")
    assert path.parent == tmp_path / "AppData" / "Local" / "AnalystAI-Log"


@pytest.mark.parametrize("value", [None, "", "not/absolute"])
def test_the_default_place_elsewhere_is_the_users_state_folder(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch, value: str | None
):
    monkeypatch.setattr(pathlib.Path, "home", lambda: tmp_path)
    if value is None:
        monkeypatch.delenv("XDG_STATE_HOME", raising=False)
    else:
        monkeypatch.setenv("XDG_STATE_HOME", value)
    path = _default_path(monkeypatch, "linux")
    assert path.parent == tmp_path / ".local" / "state" / "AnalystAI-Log"

    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    path = _default_path(monkeypatch, "linux")
    assert path.parent == tmp_path / "state" / "AnalystAI-Log"


def test_the_sink_path_defaults_outside_the_repository_and_the_temporary_folder(
    monkeypatch: pytest.MonkeyPatch,
):
    """A trail inside the tree could be committed. It must not be."""
    path = _default_path(monkeypatch, sys.platform).resolve()
    repo_root = pathlib.Path(__file__).resolve().parent.parent
    assert repo_root not in path.parents
    assert pathlib.Path(tempfile.gettempdir()).resolve() not in path.parents


def test_a_user_without_a_home_folder_still_gets_an_answer(
    monkeypatch: pytest.MonkeyPatch,
):
    """``Path.home()`` raises ``RuntimeError`` then, which is no ``OSError``."""

    def no_home() -> pathlib.Path:
        raise RuntimeError("Could not determine home directory.")

    monkeypatch.setattr(pathlib.Path, "home", no_home)
    monkeypatch.delenv("EGRESS_LOG_PATH", raising=False)
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    monkeypatch.delenv("XDG_STATE_HOME", raising=False)
    monkeypatch.setattr("app.ai.egress_log._DEFAULT_LOG", None)
    assert default_log().sink_paths() == ()


def test_the_suite_does_not_write_into_the_users_own_trail(
    monkeypatch: pytest.MonkeyPatch,
):
    """Tests are refused on purpose, and a real trail must not say so.

    Wherever the variable points for this user, and wherever the default
    is, a test's records go to a folder of the test run (``conftest.py``).
    """
    in_force = egress_log_path().resolve()
    assert pathlib.Path(tempfile.gettempdir()).resolve() in in_force.parents
    assert in_force != _default_path(monkeypatch, sys.platform).resolve()


def test_records_reach_disk_as_json_lines(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
):
    """An in-memory trail dies with the process and evidences nothing."""
    monkeypatch.setenv("EGRESS_LOG_PATH", str(tmp_path / "trail.jsonl"))
    monkeypatch.setattr("app.ai.egress_log._DEFAULT_LOG", None)

    log = default_log()
    assert log.sink_paths() == (tmp_path / "trail.jsonl",)

    context = EgressContext(log=log, session_id="sess-5", classification="secret")
    with pytest.raises(CuiViolationError):
        select_client(
            "secret",
            gateway_id="nasa-fast-luna",
            operator_attested=True,
            api_key=_GOOD_KEY,
            model="claude-opus-5-itar",
            egress=context,
        )

    written = (tmp_path / "trail.jsonl").read_text(encoding="utf-8").strip()
    assert written, "the refusal never reached disk"
    payload = json.loads(written.splitlines()[-1])
    assert payload["outcome"] == "refused"
    assert payload["gateway_id"] == "nasa-fast-luna"


def test_the_chat_route_supplies_a_context_not_just_the_gate(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
):
    """Wiring, not mechanism — and the distinction is the whole point.

    Every test above hands ``select_client`` a context it constructed
    itself, which proves the gate records when given one and says
    nothing about whether the application ever gives it one. That is
    precisely the gap that let `HANDOFF §6.6` ship: a suite that
    exercised a capability no production path reached. So this one goes
    through the real route with nothing substituted, and asserts the
    refusal lands in the process-wide log.
    """
    monkeypatch.setenv("EGRESS_LOG_PATH", str(tmp_path / "route.jsonl"))
    monkeypatch.setenv("PROJECT_ROOT", str(tmp_path / "projects"))
    monkeypatch.setattr("app.ai.egress_log._DEFAULT_LOG", None)

    from app import create_app
    from app.config import Config
    from app.routes.ai_settings import GATEWAY_ATTESTED_KEY, GATEWAY_ID_KEY

    Config.TESTING = True
    app = create_app()
    app.config.update(TESTING=True)
    client = app.test_client()

    with client.session_transaction() as flask_session:
        flask_session["classification"] = "secret"
        flask_session[GATEWAY_ID_KEY] = "nasa-fast-luna"
        flask_session[GATEWAY_ATTESTED_KEY] = True

    cid = client.post("/chat/conversations").get_json()["conversation_id"]
    response = client.post(
        f"/chat/conversations/{cid}/messages", json={"content": "anything"}
    )
    assert response.status_code == 409

    records = list(default_log())
    assert records, "the route refused but recorded nothing"
    assert records[-1].outcome is Outcome.REFUSED
    assert records[-1].gateway_id == "nasa-fast-luna"
    assert (tmp_path / "route.jsonl").exists(), "the refusal never reached disk"


def test_an_unwritable_sink_does_not_prevent_startup(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
):
    """A broken audit location must not take the tool down with it.

    It must also not look like a working trail: ``sink_paths`` reports
    what is actually attached, so a surface can say the records are
    memory-only rather than implying they survive.
    """
    blocker = tmp_path / "not-a-directory"
    blocker.write_text("", encoding="utf-8")
    monkeypatch.setenv("EGRESS_LOG_PATH", str(blocker / "trail.jsonl"))
    monkeypatch.setattr("app.ai.egress_log._DEFAULT_LOG", None)

    log = default_log()
    assert log.sink_paths() == ()
