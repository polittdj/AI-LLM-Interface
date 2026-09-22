"""The local refusal that stops an impossible prompt before it is sent.

The guard itself is covered in ``tests/test_project_workspace.py``.
This file covers the two things about it that were wrong until
2026-09-22, both of which passed every test that existed at the time:

1. **It was calibrated to roughly twice the gateway's stated capacity.**
   The former default of ``8 * 1024 * 1024`` characters is about 2.1
   million tokens at this module's own estimate. The operator confirmed
   the gateway accepts one million. So a prompt between one and two
   million tokens passed the local check and was refused on the wire —
   the exact nine-second CUI upload the guard exists to prevent. The
   bound is now *derived* from the stated ceiling, and the derivation
   is asserted rather than the resulting number, so correcting the
   ceiling corrects the test with it.

2. **It measured characters and reported them as bytes.** ``len()`` on a
   ``str`` counts code points. For ASCII the two agree and the defect
   is invisible; for accented or CJK text the analyst was shown a size
   wrong by up to 4×.

And one thing that is a standing requirement rather than a past defect:
**the refusal must not state an estimate as a measurement.** The
character count is measured and is stated exactly. The token count is
derived from a rule of thumb that is optimistic for tabular cost data,
and every appearance of it says so. A tool whose product claim is
auditability cannot afford a refusal message that sounds more certain
than its arithmetic.
"""

from __future__ import annotations

import importlib
import os

import pytest

from app.routes import chat as chat_route

# The value this guard shipped with before 2026-09-22. Named here so the
# regression is stated as a relation, not as a magic number in a
# comparison nobody can read.
FORMER_DEFAULT_CHARS = 8 * 1024 * 1024


def _refusal(client, monkeypatch, *, limit: int, content: str) -> dict:
    """Drive a real request past the guard and return the refusal body."""
    from tests.test_project_workspace import _capture_classification, _conversation

    _capture_classification(monkeypatch)
    cid = _conversation(client)
    monkeypatch.setattr(chat_route, "REQUEST_SANITY_LIMIT_CHARS", limit)
    response = client.post(
        f"/chat/conversations/{cid}/messages", json={"content": content}
    )
    assert response.status_code == 413
    return response.get_json()


class TestTheBoundIsDerivedNotGuessed:
    def test_the_default_comes_from_the_stated_gateway_capacity(self) -> None:
        """Not a literal. Change the ceiling, the bound moves with it."""
        assert chat_route._sanity_limit_default() == (
            chat_route.GATEWAY_CONTEXT_TOKENS * chat_route.CHARS_PER_TOKEN_ESTIMATE
        )

    def test_the_default_now_sits_below_the_ceiling_it_guards(self) -> None:
        """The regression, stated as the relation that was violated.

        The old default was *above* the gateway's capacity, so the guard
        could not catch the case it was written for.
        """
        assert chat_route._sanity_limit_default() < FORMER_DEFAULT_CHARS

    def test_the_bound_is_at_most_the_stated_capacity_in_tokens(self) -> None:
        estimated = (
            chat_route._sanity_limit_default() // chat_route.CHARS_PER_TOKEN_ESTIMATE
        )
        assert estimated <= chat_route.GATEWAY_CONTEXT_TOKENS


class TestTheEnvironmentOverrides:
    """An operator's existing configuration must not be silently dropped."""

    READS = (
        "REQUEST_SANITY_LIMIT_CHARS",
        "REQUEST_SANITY_LIMIT_BYTES",
        "GATEWAY_CONTEXT_TOKENS",
    )

    @classmethod
    def _reload_with(cls, env: dict[str, str]) -> dict[str, int]:
        """Reload the module under ``env`` and return a *snapshot*.

        Returning the module itself does not work and fails in a way
        that looks like the feature is broken. ``importlib.reload``
        mutates the existing module object in place and returns that
        same object, so the restoring reload in ``finally`` runs before
        the caller's assertion and the caller reads the restored value,
        not the one it set up. The snapshot is taken while the override
        is still in force.
        """
        saved = {key: os.environ.get(key) for key in cls.READS}
        for key in cls.READS:
            os.environ.pop(key, None)
        os.environ.update(env)
        try:
            module = importlib.reload(chat_route)
            return {
                "limit": module.REQUEST_SANITY_LIMIT_CHARS,
                "tokens": module.GATEWAY_CONTEXT_TOKENS,
                "ratio": module.CHARS_PER_TOKEN_ESTIMATE,
            }
        finally:
            for key in cls.READS:
                os.environ.pop(key, None)
            for key, value in saved.items():
                if value is not None:
                    os.environ[key] = value
            importlib.reload(chat_route)

    def test_the_deprecated_bytes_spelling_is_still_honoured(self) -> None:
        """It was never bytes, but an operator may have set it."""
        assert self._reload_with({"REQUEST_SANITY_LIMIT_BYTES": "4242"})["limit"] == 4242

    def test_the_correct_spelling_wins_over_the_deprecated_one(self) -> None:
        snapshot = self._reload_with(
            {
                "REQUEST_SANITY_LIMIT_CHARS": "111",
                "REQUEST_SANITY_LIMIT_BYTES": "999",
            }
        )
        assert snapshot["limit"] == 111

    def test_correcting_the_ceiling_corrects_the_bound(self) -> None:
        """The whole point of deriving it. 500k tokens -> 2M characters."""
        snapshot = self._reload_with({"GATEWAY_CONTEXT_TOKENS": "500000"})
        assert snapshot["tokens"] == 500_000
        assert snapshot["limit"] == 500_000 * snapshot["ratio"]

    def test_the_module_is_restored_after_an_override(self) -> None:
        """Otherwise this class poisons every test that runs after it."""
        self._reload_with({"GATEWAY_CONTEXT_TOKENS": "7"})
        assert chat_route.GATEWAY_CONTEXT_TOKENS == 1_000_000
        assert chat_route.REQUEST_SANITY_LIMIT_CHARS == (
            chat_route._sanity_limit_default()
        )


class TestTheRefusalNeverOverstatesItsCertainty:
    """Measured figures are exact. Derived figures say they are derived."""

    def test_the_character_count_is_stated_exactly(self, client, monkeypatch) -> None:
        body = _refusal(client, monkeypatch, limit=500, content="x" * 2_000)
        assert f"{body['assembled_chars']:,} characters" in body["message"]

    def test_the_token_figure_is_labelled_an_estimate(
        self, client, monkeypatch
    ) -> None:
        body = _refusal(client, monkeypatch, limit=500, content="x" * 2_000)
        assert "estimate" in body["message"].lower()
        assert body["estimated_tokens_is_an_estimate"] is True

    def test_it_does_not_claim_no_model_can_accept_the_prompt(
        self, client, monkeypatch
    ) -> None:
        """The former wording. It was a certainty the guard could not hold.

        With the bound derived from *this* gateway's stated capacity,
        the refusal speaks about this gateway and not about every model
        that exists.
        """
        body = _refusal(client, monkeypatch, limit=500, content="x" * 2_000)
        assert "no model can" not in body["message"].lower()
        assert f"{body['gateway_context_tokens']:,}" in body["message"]

    def test_it_warns_that_tabular_material_tokenizes_worse(
        self, client, monkeypatch
    ) -> None:
        """The estimate is optimistic for exactly the operator's corpus."""
        body = _refusal(client, monkeypatch, limit=500, content="x" * 2_000)
        assert "tokenize worse" in body["message"]

    def test_it_still_says_nothing_was_transmitted(
        self, client, monkeypatch
    ) -> None:
        """The single most important sentence in the payload. Do not lose it."""
        body = _refusal(client, monkeypatch, limit=500, content="x" * 2_000)
        assert "did not leave this machine" in body["message"]


class TestTheTwoFieldSpellingsAgree:
    """Two names for one number will drift. Assert the agreement, per §8.1o.

    ``assembled_bytes`` and ``limit_bytes`` are kept so an older client
    or an older log reader is not told the field vanished. A test that
    pinned only the new names would pass identically if the deprecated
    pair were left behind holding a stale value.
    """

    @pytest.fixture
    def body(self, client, monkeypatch) -> dict:
        return _refusal(client, monkeypatch, limit=500, content="x" * 2_000)

    def test_the_assembled_size_agrees_across_both_spellings(self, body) -> None:
        assert body["assembled_bytes"] == body["assembled_chars"]

    def test_the_limit_agrees_across_both_spellings(self, body) -> None:
        assert body["limit_bytes"] == body["limit_chars"]

    def test_the_refusal_only_fires_when_the_size_exceeds_the_limit(
        self, body
    ) -> None:
        assert body["assembled_chars"] > body["limit_chars"]

    def test_the_token_estimate_is_the_size_over_the_ratio(self, body) -> None:
        assert body["estimated_tokens"] == (
            body["assembled_chars"] // chat_route.CHARS_PER_TOKEN_ESTIMATE
        )
