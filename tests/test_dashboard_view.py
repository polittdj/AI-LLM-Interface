"""Tests for :mod:`app.web.dashboard_view` — server-rendered dashboard.

Mirror :mod:`tests/test_upload_view.py` fixtures: monkeypatch the
``UPLOAD_ROOT`` to ``tmp_path`` and the ``MAX_UPLOAD_BYTES`` to a
modest value so individual tests run isolated from each other.
"""

from __future__ import annotations

import pathlib
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from io import BytesIO

import pytest
from flask import Flask
from flask.testing import FlaskClient

from app import create_app
from app.config import Config
from app.engine.exceptions import CircularDependencyError
from app.metrics.dashboard.parser_backed_provider import ParserBackedMetricsProvider
from app.models import Schedule, Task
from app.parsers.exceptions import (
    COMUnavailableError,
    CorruptScheduleError,
    MPOpenError,
)
from app.web import dashboard_series_view, dashboard_view

# Every test here needs the legacy schedule pages, which a stock launch no
# longer registers (operator ruling 2026-12-22). The marker has
# tests/conftest.py switch them on for each ``create_app()`` below.
pytestmark = pytest.mark.legacy_dashboard


@pytest.fixture()
def upload_app(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> Flask:
    monkeypatch.setattr(Config, "UPLOAD_ROOT", tmp_path / "uploads")
    monkeypatch.setattr(Config, "MAX_UPLOAD_BYTES", 7 * 1024 * 1024)
    return create_app()


@pytest.fixture()
def upload_client(upload_app: Flask) -> Iterator[FlaskClient]:
    with upload_app.test_client() as test_client:
        yield test_client


def _post_file(
    client: FlaskClient,
    *,
    filename: str = "schedule.mpp",
    content: bytes = b"hello world",
):  # noqa: ANN202
    return client.post(
        "/upload",
        data={"file": (BytesIO(content), filename)},
        content_type="multipart/form-data",
    )


def _upload_and_dashboard(
    client: FlaskClient,
    filename: str = "schedule.mpp",
):  # noqa: ANN202
    upload = _post_file(client, filename=filename)
    assert upload.status_code == 201
    file_id = upload.get_json()["file_id"]
    response = client.get(f"/dashboard/{file_id}")
    return file_id, response


# ----------------------------------------------------------------------
# Format / membership gates
# ----------------------------------------------------------------------


def test_dashboard_with_bad_file_id_returns_400(
    upload_client: FlaskClient,
) -> None:
    # Use a 32-char string that is not lowercase hex so the route
    # matches but the regex check rejects it.
    response = upload_client.get("/dashboard/" + "z" * 32)
    assert response.status_code == 400


def test_dashboard_with_invalid_format_hex_path_returns_400(
    upload_client: FlaskClient,
) -> None:
    # 31 chars (one short)
    response = upload_client.get("/dashboard/" + "0" * 31)
    assert response.status_code == 400


def test_dashboard_uppercase_hex_returns_400(
    upload_client: FlaskClient,
) -> None:
    response = upload_client.get("/dashboard/" + "A" * 32)
    assert response.status_code == 400


def test_dashboard_unknown_file_id_returns_404(
    upload_client: FlaskClient,
) -> None:
    response = upload_client.get("/dashboard/" + "0" * 32)
    assert response.status_code == 404


# ----------------------------------------------------------------------
# Happy path
# ----------------------------------------------------------------------


def test_dashboard_after_upload_returns_200_html(
    upload_client: FlaskClient,
) -> None:
    _, response = _upload_and_dashboard(upload_client)
    assert response.status_code == 200
    assert response.headers["Content-Type"].startswith("text/html")


def test_dashboard_body_contains_original_filename(
    upload_client: FlaskClient,
) -> None:
    _, response = _upload_and_dashboard(upload_client, filename="alpha.mpp")
    body = response.get_data(as_text=True)
    assert "alpha.mpp" in body


def test_dashboard_body_contains_mock_data_banner(
    upload_client: FlaskClient,
) -> None:
    _, response = _upload_and_dashboard(upload_client)
    body = response.get_data(as_text=True)
    assert "MOCK DATA" in body
    assert "mock-data-banner" in body


def test_dashboard_body_contains_health_score_numeric_value(
    upload_client: FlaskClient,
) -> None:
    """Three scenarios: score is one of 88, 64, or 38. The body must
    contain whichever value matches the file_id-derived scenario."""
    _, response = _upload_and_dashboard(upload_client)
    body = response.get_data(as_text=True)
    assert any(str(v) in body for v in (88, 64, 38))


def test_dashboard_body_contains_tier_label(
    upload_client: FlaskClient,
) -> None:
    _, response = _upload_and_dashboard(upload_client)
    body = response.get_data(as_text=True)
    assert any(label in body for label in ("Healthy", "At Risk", "Critical"))


def test_dashboard_body_contains_all_dcma_14_card_display_names(
    upload_client: FlaskClient,
) -> None:
    _, response = _upload_and_dashboard(upload_client)
    body = response.get_data(as_text=True)
    expected_names = (
        "Logic Density",
        "Leads",
        "Lags",
        "Relationship Types",
        "Hard Constraints",
        "High Float",
        "Negative Float",
        "High Duration",
        "Invalid Dates",
        "Resources",
        "Missed Tasks",
        "Critical Path Test",
        "Critical Path Length Index",
        "Baseline Execution Index",
    )
    for name in expected_names:
        assert name in body, f"missing display_name in dashboard body: {name}"


def test_dashboard_body_contains_executive_summary(
    upload_client: FlaskClient,
) -> None:
    _, response = _upload_and_dashboard(upload_client)
    body = response.get_data(as_text=True)
    assert "Executive summary" in body


def test_dashboard_body_contains_at_least_four_sparklines(
    upload_client: FlaskClient,
) -> None:
    _, response = _upload_and_dashboard(upload_client)
    body = response.get_data(as_text=True)
    assert body.count('class="sparkline-svg"') >= 4


def test_dashboard_body_contains_role_meter_on_gauge(
    upload_client: FlaskClient,
) -> None:
    _, response = _upload_and_dashboard(upload_client)
    body = response.get_data(as_text=True)
    assert 'role="meter"' in body
    assert 'aria-valuemin="0"' in body
    assert 'aria-valuemax="100"' in body


def test_dashboard_each_metric_card_has_unique_card_name_id(
    upload_client: FlaskClient,
) -> None:
    import re

    _, response = _upload_and_dashboard(upload_client)
    body = response.get_data(as_text=True)
    ids = re.findall(r'id="(card-[a-z0-9_]+-name)"', body)
    assert ids, "no card-<slug>-name ids found"
    assert len(ids) == len(set(ids)), f"duplicate card name ids: {ids}"


def test_dashboard_view_blueprint_registered(upload_app: Flask) -> None:
    assert "dashboard_view" in upload_app.blueprints


def test_static_assets_still_served_after_dashboard_blueprint(
    upload_client: FlaskClient,
) -> None:
    # The dashboard first, and that it asks for its own two files. Without
    # this the four fetches below passed against an application that has no
    # dashboard blueprint at all (review, 2026-12-23).
    _, dashboard = _upload_and_dashboard(upload_client)
    assert dashboard.status_code == 200
    page = dashboard.get_data(as_text=True)
    assert 'href="/static/css/dashboard.css"' in page
    assert 'src="/static/js/dashboard.js"' in page

    css_response = upload_client.get("/static/css/upload.css")
    assert css_response.status_code == 200
    js_response = upload_client.get("/static/js/upload.js")
    assert js_response.status_code == 200
    dashboard_css_response = upload_client.get("/static/css/dashboard.css")
    assert dashboard_css_response.status_code == 200
    dashboard_js_response = upload_client.get("/static/js/dashboard.js")
    assert dashboard_js_response.status_code == 200


# ----------------------------------------------------------------------
# M13 Block 3: AI narrative integration — template-layer assertions
# ----------------------------------------------------------------------


def test_dashboard_renders_ai_narrative_button(
    upload_client: FlaskClient,
) -> None:
    _, response = _upload_and_dashboard(upload_client)
    body = response.get_data(as_text=True)
    assert 'id="ai-narrative-button"' in body
    assert 'type="button"' in body
    assert "Generate AI narrative" in body
    assert 'id="ai-narrative-status"' in body
    assert 'role="status"' in body


def test_dashboard_embeds_ai_metrics_payload_as_valid_json(
    upload_client: FlaskClient,
) -> None:
    import json
    import re

    _, response = _upload_and_dashboard(upload_client)
    body = response.get_data(as_text=True)
    m = re.search(
        r'<script id="ai-narrative-payload"[^>]*>(.*?)</script>',
        body,
        re.DOTALL,
    )
    assert m, "ai-narrative-payload script block not found"
    payload = json.loads(m.group(1))
    assert isinstance(payload, dict)
    assert payload, "metrics payload must be non-empty"
    assert "filename" in payload
    assert "health_score" in payload
    assert "health_tier" in payload
    assert "mock_scenario" in payload
    assert any(
        "Logic Density" in k or "Hard Constraints" in k
        for k in payload.keys()
    )


def test_dashboard_embeds_filename_in_sensitive_strings(
    upload_client: FlaskClient,
) -> None:
    import json
    import re

    upload = _post_file(upload_client, filename="alpha.mpp")
    file_id = upload.get_json()["file_id"]
    response = upload_client.get(f"/dashboard/{file_id}")
    body = response.get_data(as_text=True)
    m = re.search(
        r'<script id="ai-narrative-sensitive"[^>]*>(.*?)</script>',
        body,
        re.DOTALL,
    )
    assert m, "ai-narrative-sensitive script block not found"
    sens = json.loads(m.group(1))
    assert isinstance(sens, list)
    assert sens == ["alpha.mpp"]


# ----------------------------------------------------------------------
# M13 Block 4 Step A: classification toggle scaffolding —
# render-context assertions. Step A delivers non-functional markup;
# Step B will add JS + integration tests, Step C will add CSS polish.
# ----------------------------------------------------------------------


def test_dashboard_passes_cui_safe_mode_true_when_env_set(
    upload_client: FlaskClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import re

    monkeypatch.setattr(Config, "CUI_SAFE_MODE", True)
    _, response = _upload_and_dashboard(upload_client)
    body = response.get_data(as_text=True)
    assert 'data-cui-safe-mode="true"' in body
    unclassified_radio = re.search(
        r'<input[^>]*name="classification"[^>]*value="unclassified"[^>]*>',
        body,
    )
    assert unclassified_radio is not None, "unclassified radio not rendered"
    radio_html = unclassified_radio.group(0)
    assert "disabled" in radio_html
    assert 'aria-disabled="true"' in radio_html


def test_dashboard_passes_cui_safe_mode_false_when_env_unset(
    upload_client: FlaskClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import re

    monkeypatch.setattr(Config, "CUI_SAFE_MODE", False)
    _, response = _upload_and_dashboard(upload_client)
    body = response.get_data(as_text=True)
    assert 'data-cui-safe-mode="false"' in body
    unclassified_radio = re.search(
        r'<input[^>]*name="classification"[^>]*value="unclassified"[^>]*>',
        body,
    )
    assert unclassified_radio is not None, "unclassified radio not rendered"
    radio_html = unclassified_radio.group(0)
    # Step A: both radios are unconditionally disabled until Step B
    # lands the JS that POSTs to /classification. This prevents UI
    # state from diverging from server session state (Codex P2).
    assert "disabled" in radio_html
    assert 'aria-disabled="true"' in radio_html


def test_dashboard_passes_cloud_model_and_endpoint(
    upload_client: FlaskClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "app.web.dashboard_view.CLAUDE_MODEL_ID", "claude-test-model"
    )
    monkeypatch.setattr(
        "app.web.dashboard_view.CLAUDE_API_ENDPOINT",
        "https://test.example.invalid/v1/messages",
    )
    _, response = _upload_and_dashboard(upload_client)
    body = response.get_data(as_text=True)
    assert 'data-cloud-model="claude-test-model"' in body
    assert (
        'data-cloud-endpoint="https://test.example.invalid/v1/messages"'
        in body
    )


def test_dashboard_renders_classification_toggle_section(
    upload_client: FlaskClient,
) -> None:
    import re

    _, response = _upload_and_dashboard(upload_client)
    body = response.get_data(as_text=True)
    assert 'id="classification-toggle"' in body
    cui_radio = re.search(
        r'<input[^>]*name="classification"[^>]*value="cui"[^>]*>',
        body,
    )
    unclassified_radio = re.search(
        r'<input[^>]*name="classification"[^>]*value="unclassified"[^>]*>',
        body,
    )
    assert cui_radio is not None, "cui radio missing"
    assert unclassified_radio is not None, "unclassified radio missing"
    # Default session classification is "cui" — only cui radio is checked.
    # Both radios are disabled in Step A (no JS handler yet).
    assert "checked" in cui_radio.group(0)
    assert "checked" not in unclassified_radio.group(0)
    assert "disabled" in cui_radio.group(0)
    assert "disabled" in unclassified_radio.group(0)


def test_dashboard_classification_toggle_reflects_session_unclassified(
    upload_client: FlaskClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import re

    monkeypatch.setattr(Config, "CUI_SAFE_MODE", False)
    upload = _post_file(upload_client)
    assert upload.status_code == 201
    file_id = upload.get_json()["file_id"]
    with upload_client.session_transaction() as flask_session:
        flask_session["classification"] = "unclassified"
    response = upload_client.get(f"/dashboard/{file_id}")
    body = response.get_data(as_text=True)
    cui_radio = re.search(
        r'<input[^>]*name="classification"[^>]*value="cui"[^>]*>',
        body,
    )
    unclassified_radio = re.search(
        r'<input[^>]*name="classification"[^>]*value="unclassified"[^>]*>',
        body,
    )
    assert cui_radio is not None
    assert unclassified_radio is not None
    assert "checked" not in cui_radio.group(0)
    assert "checked" in unclassified_radio.group(0)


def test_dashboard_classification_toggle_renders_noscript_warning(
    upload_client: FlaskClient,
) -> None:
    _, response = _upload_and_dashboard(upload_client)
    body = response.get_data(as_text=True)
    assert "<noscript>" in body
    assert "</noscript>" in body
    assert "JavaScript is required" in body


def test_dashboard_classification_toggle_both_radios_disabled_in_step_a(
    upload_client: FlaskClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Codex P2: prevent UI/session-state divergence by disabling
    both radios unconditionally in Step A. The toggle becomes
    functional in Step B, when JS POSTs to /classification."""
    import re

    # Verify under both cui_safe_mode states — neither should let
    # a user mutate DOM-side classification while session is stale.
    for cui_safe in (True, False):
        monkeypatch.setattr(Config, "CUI_SAFE_MODE", cui_safe)
        _, response = _upload_and_dashboard(upload_client)
        body = response.get_data(as_text=True)
        cui_radio = re.search(
            r'<input[^>]*name="classification"[^>]*value="cui"[^>]*>',
            body,
        )
        unclassified_radio = re.search(
            r'<input[^>]*name="classification"[^>]*value="unclassified"[^>]*>',
            body,
        )
        assert cui_radio is not None
        assert unclassified_radio is not None
        assert "disabled" in cui_radio.group(0), (
            f"cui radio not disabled when CUI_SAFE_MODE={cui_safe}"
        )
        assert 'aria-disabled="true"' in cui_radio.group(0)
        assert "disabled" in unclassified_radio.group(0), (
            f"unclassified radio not disabled when CUI_SAFE_MODE={cui_safe}"
        )
        assert 'aria-disabled="true"' in unclassified_radio.group(0)


# ----------------------------------------------------------------------
# A schedule that could not be read
# ----------------------------------------------------------------------

_PATH_IN_ERROR = r"C:\Users\analyst\AppData\Local\Temp\secret-program.mpp"


@pytest.mark.parametrize(
    ("error", "said"),
    [
        (COMUnavailableError(_PATH_IN_ERROR), "could not start it on this computer"),
        (MPOpenError(_PATH_IN_ERROR), "Microsoft Project would not open it."),
        (MPOpenError(_PATH_IN_ERROR, reason="step 2"), "would not open it: step 2."),
        (COMUnavailableError(_PATH_IN_ERROR, reason="step 1"), "on this computer: step 1."),
        (CorruptScheduleError(_PATH_IN_ERROR), "analysed (CorruptScheduleError)"),
        (CorruptScheduleError(_PATH_IN_ERROR, reason="step 3"), "step 3 (CorruptScheduleError)"),
        (CircularDependencyError({1, 2}), "CircularDependencyError"),
    ],
)
def test_a_schedule_that_cannot_be_read_says_so_without_its_path(
    upload_client: FlaskClient,
    monkeypatch: pytest.MonkeyPatch,
    error: Exception,
    said: str,
) -> None:
    """These were bare 500s.

    They are reachable where ``LEGACY_DASHBOARD_ENABLED`` and
    ``SCHEDULE_PARSER_ENABLED`` are both set. From #128 until 2026-12-22
    the launcher set the second; it sets neither now.
    """

    def unreadable(_path: str) -> None:
        raise error

    monkeypatch.setattr(
        dashboard_view,
        "get_active_provider",
        lambda: ParserBackedMetricsProvider(parse_fn=unreadable),
    )
    _, response = _upload_and_dashboard(upload_client)

    assert response.status_code == 503
    assert said in response.get_data(as_text=True)
    assert "secret-program" not in response.get_data(as_text=True)


def _behind_its_deadline(_path: str) -> Schedule:
    """What the reader brings back from a file with a late task in it."""
    early, late = datetime(2026, 2, 9, 8, tzinfo=UTC), datetime(2026, 2, 13, 17, tzinfo=UTC)
    return Schedule(
        project_calendar_hours_per_day=8.0,
        project_start=datetime(2026, 1, 5, 8, tzinfo=UTC),
        status_date=datetime(2026, 2, 6, 17, tzinfo=UTC),
        tasks=[
            Task(
                unique_id=uid,
                task_id=uid,
                name=f"T{uid}",
                duration_minutes=2400,
                early_start=early,
                early_finish=late,
                late_start=early + timedelta(minutes=slack),
                late_finish=late + timedelta(minutes=slack),
                total_slack_minutes=slack,
            )
            for uid, slack in ((1, 480), (2, -7200))
        ],
        reader_summary=["Task calendar 'Night <b>Shift</b>' was not read, for 2 task(s)"],
        slack_is_from_project=True,
    )


@pytest.mark.parametrize("page", ["dashboard", "series"])
def test_the_limits_of_the_figures_are_on_the_page(
    upload_client: FlaskClient, monkeypatch: pytest.MonkeyPatch, page: str
) -> None:
    provider = ParserBackedMetricsProvider(parse_fn=_behind_its_deadline)
    for view in (dashboard_view, dashboard_series_view):
        monkeypatch.setattr(view, "get_active_provider", lambda: provider)
    _, response = _upload_and_dashboard(upload_client)
    if page == "series":
        response = upload_client.get("/series")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Before using these figures" in html
    assert "1 of 2 unfinished tasks" in html
    assert "Night &lt;b&gt;Shift&lt;/b&gt;" in html, "missing, or not escaped"
    assert "Uses the total slack Microsoft Project calculated." in html
    assert "Not reported. This tool" in html
    # The narrative prompt is built from this block, and may leave the machine.
    if page == "dashboard":
        payload = html.split('id="ai-narrative-payload"')[1].split("</script>")[0]
        assert "Negative Float" in payload
        assert "Not reported. This tool's own critical path does not match" in payload
        assert "Night" not in payload
