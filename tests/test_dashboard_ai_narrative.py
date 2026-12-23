"""End-to-end tests for the M13 Block 3 dashboard ↔ /ai-analyze wiring.

The dashboard (M13 Block 2) embeds a JSON metrics payload + a
sensitive_strings list in two ``<script type="application/json">``
blocks. The vanilla-JS module loaded on the page POSTs that payload
to the M12 ``/ai-analyze`` endpoint when the analyst clicks the
"Generate AI narrative" button.

These tests assert the full Python-side path that the JS exercises:
extract the embedded payload, POST it to ``/ai-analyze``, and verify
the response shape under each classification + availability state.
The AI clients are subclassed so isinstance() checks inside the
route still route correctly while transport stays in-process.
"""

from __future__ import annotations

import json
import pathlib
import re
from collections.abc import Iterator
from io import BytesIO

import pytest
from flask import Flask
from flask.testing import FlaskClient

from app import create_app
from app.ai import (
    CLAUDE_API_ENDPOINT,
    CLAUDE_MODEL_ID,
    ClaudeClient,
    OllamaClient,
)
from app.config import Config
from app.routes.ai_analyze import OLLAMA_HALT_MESSAGE

# Every test here needs the legacy schedule pages, which a stock launch no
# longer registers (operator ruling 2026-12-22). The marker has
# tests/conftest.py switch them on for each ``create_app()`` below.
pytestmark = pytest.mark.legacy_dashboard

# ----------------------------------------------------------------------
# Fixtures + helpers
# ----------------------------------------------------------------------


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


def _extract_payload(body: str) -> dict[str, object]:
    """Parse the two embedded JSON script blocks the dashboard renders.

    Returns the dict shape /ai-analyze expects:
    ``{"metrics": {...}, "sensitive_strings": [...]}``.
    """
    metrics_match = re.search(
        r'<script id="ai-narrative-payload"[^>]*>(.*?)</script>',
        body,
        re.DOTALL,
    )
    sens_match = re.search(
        r'<script id="ai-narrative-sensitive"[^>]*>(.*?)</script>',
        body,
        re.DOTALL,
    )
    assert metrics_match, "ai-narrative-payload script block missing"
    assert sens_match, "ai-narrative-sensitive script block missing"
    return {
        "metrics": json.loads(metrics_match.group(1)),
        "sensitive_strings": json.loads(sens_match.group(1)),
    }


def _upload_and_extract_payload(
    client: FlaskClient, filename: str = "schedule.mpp"
) -> dict[str, object]:
    upload = _post_file(client, filename=filename)
    assert upload.status_code == 201
    file_id = upload.get_json()["file_id"]
    response = client.get(f"/dashboard/{file_id}")
    assert response.status_code == 200
    return _extract_payload(response.get_data(as_text=True))


# ----------------------------------------------------------------------
# Fakes — subclasses keep ``isinstance(client, OllamaClient)`` checks
# in the route honest while transport stays in-process.
# ----------------------------------------------------------------------


class _CapturingOllamaClient(OllamaClient):
    """OllamaClient subclass that records every prompt it sees."""

    def __init__(
        self,
        *,
        is_available: bool = True,
        narrative_chunks: tuple[str, ...] = (
            "AI narrative referencing ",
            "<TASK_1>",
            ".",
        ),
    ) -> None:
        super().__init__()
        self.captured_prompts: list[str] = []
        self._is_available = is_available
        self._narrative_chunks = narrative_chunks

    def is_available(self) -> bool:  # type: ignore[override]
        return self._is_available

    def generate(self, prompt: str) -> Iterator[str]:  # type: ignore[override]
        self.captured_prompts.append(prompt)
        yield from self._narrative_chunks


class _CapturingClaudeClient(ClaudeClient):
    """ClaudeClient subclass that records prompts and skips the
    real ``ClaudeClient.__init__`` CUI-safe-mode gate so tests can
    drive the cloud-routing path without flipping global config."""

    def __init__(
        self,
        narrative_chunks: tuple[str, ...] = (
            "Cloud narrative referencing ",
            "<TASK_1>",
            ".",
        ),
    ) -> None:
        # Intentionally skip super().__init__ — the parent gate is
        # enforced by select_client in production; tests bypass that
        # gate by monkeypatching select_client itself.
        self._model = CLAUDE_MODEL_ID
        self.captured_prompts: list[str] = []
        self._narrative_chunks = narrative_chunks

    def is_available(self) -> bool:  # type: ignore[override]
        return True

    def generate(self, prompt: str) -> Iterator[str]:  # type: ignore[override]
        self.captured_prompts.append(prompt)
        yield from self._narrative_chunks


def _patch_select_client(
    monkeypatch: pytest.MonkeyPatch, fake: OllamaClient | ClaudeClient
) -> None:
    """Force the route to receive ``fake`` regardless of classification."""

    monkeypatch.setattr(
        "app.routes.ai_analyze.select_client",
        lambda classification: fake,
    )


# ----------------------------------------------------------------------
# 1. Happy path — dashboard payload posts cleanly
# ----------------------------------------------------------------------


def test_post_ai_analyze_with_dashboard_payload_succeeds(
    upload_client: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = _upload_and_extract_payload(upload_client)
    fake = _CapturingOllamaClient(
        narrative_chunks=("Schedule narrative for ", "<TASK_1>", ".")
    )
    _patch_select_client(monkeypatch, fake)

    response = upload_client.post("/ai-analyze", json=payload)

    assert response.status_code == 200
    body = response.get_json()
    # Filename round-trips through sanitize/desanitize: the response
    # narrative must contain the original filename even though the
    # captured prompt did not.
    assert "schedule.mpp" in body["narrative"]
    assert body["backend"] == "ollama"
    assert body["classification"] == "cui"
    assert len(fake.captured_prompts) == 1


# ----------------------------------------------------------------------
# 2. Sanitizer round-trip — original filename never reaches the LLM
# ----------------------------------------------------------------------


def test_post_ai_analyze_sanitizes_filename_in_prompt(
    upload_client: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = _upload_and_extract_payload(
        upload_client, filename="Apollo_secret_v3.mpp"
    )
    fake = _CapturingOllamaClient(
        narrative_chunks=(
            "The scheduled work in ",
            "<TASK_1>",
            " is on track.",
        )
    )
    _patch_select_client(monkeypatch, fake)

    response = upload_client.post("/ai-analyze", json=payload)

    assert response.status_code == 200
    captured_prompt = fake.captured_prompts[0]
    # Sanitizer must replace the filename with an opaque label before
    # the prompt reaches the AI client.
    assert "Apollo_secret_v3" not in captured_prompt
    assert "<TASK_1>" in captured_prompt
    # Desanitize on the way out restores the filename for the analyst.
    body = response.get_json()
    assert "Apollo_secret_v3.mpp" in body["narrative"]
    assert "<TASK_1>" not in body["narrative"]


# ----------------------------------------------------------------------
# 3 + 4. Validator — empty sensitive_strings or metrics → 400
# ----------------------------------------------------------------------


def test_post_ai_analyze_with_empty_sensitive_strings_returns_400(
    upload_client: FlaskClient,
) -> None:
    response = upload_client.post(
        "/ai-analyze",
        json={"metrics": {"BEI": 0.95}, "sensitive_strings": []},
    )
    assert response.status_code == 400
    assert response.get_json()["error"] == "invalid_sensitive_strings"


def test_post_ai_analyze_with_empty_metrics_returns_400(
    upload_client: FlaskClient,
) -> None:
    response = upload_client.post(
        "/ai-analyze",
        json={"metrics": {}, "sensitive_strings": ["foo"]},
    )
    assert response.status_code == 400
    assert response.get_json()["error"] == "invalid_metrics"


# ----------------------------------------------------------------------
# 5. Default classification routes through the local Ollama path
# ----------------------------------------------------------------------


def test_post_ai_analyze_under_cui_calls_ollama_path(
    upload_client: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = _upload_and_extract_payload(upload_client)
    fake = _CapturingOllamaClient()
    _patch_select_client(monkeypatch, fake)

    response = upload_client.post("/ai-analyze", json=payload)

    assert response.status_code == 200
    body = response.get_json()
    assert body["backend"] == "ollama"
    assert body["classification"] == "cui"
    assert len(fake.captured_prompts) == 1
    # The captured prompt is the sanitized prompt — it must not
    # contain the original filename.
    assert "schedule.mpp" not in fake.captured_prompts[0]


# ----------------------------------------------------------------------
# 6. Unclassified routes through the cloud path and emits banner meta
# ----------------------------------------------------------------------


def test_post_ai_analyze_under_unclassified_includes_banner_meta(
    upload_client: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = _upload_and_extract_payload(upload_client)
    fake = _CapturingClaudeClient()
    _patch_select_client(monkeypatch, fake)
    with upload_client.session_transaction() as sess:
        sess["classification"] = "unclassified"

    response = upload_client.post("/ai-analyze", json=payload)

    assert response.status_code == 200
    body = response.get_json()
    assert body["backend"] == "claude"
    assert body["classification"] == "unclassified"
    assert body["banner"] == {
        "model": CLAUDE_MODEL_ID,
        "endpoint": CLAUDE_API_ENDPOINT,
    }


# ----------------------------------------------------------------------
# 7. §2f halt — Ollama unavailable under CUI returns 503 plain text
# ----------------------------------------------------------------------


def test_post_ai_analyze_when_ollama_unavailable_returns_503_plaintext(
    upload_client: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = _upload_and_extract_payload(upload_client)
    fake = _CapturingOllamaClient(is_available=False)
    _patch_select_client(monkeypatch, fake)

    response = upload_client.post("/ai-analyze", json=payload)

    assert response.status_code == 503
    assert response.headers["Content-Type"].startswith("text/plain")
    assert response.data.decode() == OLLAMA_HALT_MESSAGE
    # No prompt ever reached the client because is_available() failed.
    assert fake.captured_prompts == []


# ----------------------------------------------------------------------
# 8. Classification echo — response always includes the active classification
# ----------------------------------------------------------------------


def test_post_ai_analyze_response_includes_classification_field(
    upload_client: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = _upload_and_extract_payload(upload_client)
    fake = _CapturingOllamaClient()
    _patch_select_client(monkeypatch, fake)

    response = upload_client.post("/ai-analyze", json=payload)

    assert response.status_code == 200
    assert response.get_json()["classification"] == "cui"
