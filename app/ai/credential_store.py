"""Storage for accredited-gateway API credentials.

Where a gateway key must never go, and why each is a real temptation:

* **A Flask session cookie.** Flask's default session is a *signed*
  cookie, not an encrypted one. Signing proves the browser did not edit
  it; it does nothing to hide the contents, which are base64 and
  trivially readable. A key placed there is a key handed to anyone with
  the browser, a proxy log, or a disk image.
* **A config file or environment variable in the repo tree.** Per
  ``cui-compliance-constraints §2c`` nothing sensitive is committed, and
  a file under the working tree is one ``git add -A`` from permanent.
* **Any log line.** Per §2d this module logs nothing, and no accessor
  returns the key as a side effect of describing it.

What is supported:

* :class:`InMemoryCredentialStore` — the default. Process lifetime only.
  The key is re-entered after a restart, which is a feature rather than
  a limitation: a credential that survives no longer than the process
  cannot be recovered from a stolen disk.
* :class:`KeyringCredentialStore` — optional persistence through the
  operating system's own secret store (Windows Credential Manager via
  the ``keyring`` package), which requires no administrator rights to
  use. It **fails closed**: if the backend is missing or refuses, the
  store raises rather than silently falling back to a plaintext file.
  A credential manager that quietly degrades to plaintext is worse than
  one that never existed, because the operator stops checking.

Reads never return the secret. :meth:`CredentialStore.fingerprint`
reports prefix and length only — enough to tell a real gateway key from
a pasted placeholder, not enough to use.
"""

from __future__ import annotations

import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass

KEYRING_SERVICE = "schedule-forensics-gateway"
"""Service name under which keys are filed in the OS secret store."""

_FINGERPRINT_PREFIX_CHARS = 3


class CredentialError(RuntimeError):
    """Raised when a credential cannot be stored or retrieved.

    Never carries the credential itself, and never carries enough of it
    to be useful to a reader of the traceback.
    """


@dataclass(frozen=True, slots=True)
class CredentialFingerprint:
    """Non-disclosing description of a stored credential.

    ``prefix`` is the first few characters, which is what distinguishes
    a LiteLLM virtual key (``sk-…``) from a placeholder (``you…``) — the
    exact discrimination an operator needs when a gateway answers 401.
    """

    prefix: str
    length: int

    def __str__(self) -> str:
        return f"{self.prefix}… ({self.length} characters)"

    @classmethod
    def of(cls, secret: str) -> CredentialFingerprint:
        return cls(prefix=secret[:_FINGERPRINT_PREFIX_CHARS], length=len(secret))


class CredentialStore(ABC):
    """Stores one gateway credential per (session, gateway) pair.

    Scoping by session keeps one analyst's credential out of another's
    requests on a shared process, and keeps a key entered for one
    gateway from being sent to a different one.
    """

    @abstractmethod
    def put(self, session_id: str, gateway_id: str, secret: str) -> None:
        """Store a credential. An empty secret is a deletion."""

    @abstractmethod
    def get(self, session_id: str, gateway_id: str) -> str | None:
        """Return the stored credential, or None if absent."""

    @abstractmethod
    def delete(self, session_id: str, gateway_id: str) -> None:
        """Remove a credential. Absent is not an error."""

    def fingerprint(
        self, session_id: str, gateway_id: str
    ) -> CredentialFingerprint | None:
        """Describe the stored credential without disclosing it.

        This is the only read any UI, log, or API response should use.
        """
        secret = self.get(session_id, gateway_id)
        return CredentialFingerprint.of(secret) if secret else None

    def has(self, session_id: str, gateway_id: str) -> bool:
        return self.get(session_id, gateway_id) is not None


class InMemoryCredentialStore(CredentialStore):
    """Process-lifetime credential store. Never touches disk.

    Thread-safe, because a Flask development or WSGI server handles
    requests concurrently and a dict mutated from several threads is a
    race waiting to surface as one analyst seeing another's state.
    """

    def __init__(self) -> None:
        self._entries: dict[tuple[str, str], str] = {}
        self._lock = threading.Lock()

    def put(self, session_id: str, gateway_id: str, secret: str) -> None:
        key = (session_id, gateway_id)
        with self._lock:
            if not secret:
                self._entries.pop(key, None)
            else:
                self._entries[key] = secret

    def get(self, session_id: str, gateway_id: str) -> str | None:
        with self._lock:
            return self._entries.get((session_id, gateway_id))

    def delete(self, session_id: str, gateway_id: str) -> None:
        with self._lock:
            self._entries.pop((session_id, gateway_id), None)

    def clear_session(self, session_id: str) -> int:
        """Drop every credential for one session. Returns the count removed.

        Called on session end so a credential does not outlive the
        analyst's work, per the zero-persistence posture in
        ``cui-compliance-constraints §2c``.
        """
        with self._lock:
            doomed = [key for key in self._entries if key[0] == session_id]
            for key in doomed:
                del self._entries[key]
            return len(doomed)

    def clear_all(self) -> None:
        with self._lock:
            self._entries.clear()


class KeyringCredentialStore(CredentialStore):
    """Persists credentials in the OS secret store via ``keyring``.

    On Windows this is Credential Manager, which needs no administrator
    rights — a hard requirement for the target workstation
    (``CLAUDE.md §1``).

    Session scoping is deliberately dropped here: the OS store is
    per-user, and pretending otherwise by embedding a session id in the
    key name would strand credentials under dead session ids forever.
    Entries are filed under the gateway id alone.
    """

    def __init__(self, service: str = KEYRING_SERVICE) -> None:
        self._service = service

    def _backend(self):  # noqa: ANN202 - third-party module, lazily imported
        try:
            import keyring
        except ImportError as exc:
            raise CredentialError(
                "Persistent credential storage requires the 'keyring' "
                "package, which is not installed. Install it with: "
                "pip install keyring — or use the in-memory store, which "
                "requires re-entering the key after each restart."
            ) from exc
        return keyring

    def put(self, session_id: str, gateway_id: str, secret: str) -> None:
        keyring = self._backend()
        try:
            if not secret:
                self.delete(session_id, gateway_id)
                return
            keyring.set_password(self._service, gateway_id, secret)
        except Exception as exc:
            raise CredentialError(
                f"The operating system credential store refused to save the "
                f"key for gateway {gateway_id!r} ({type(exc).__name__}). The "
                f"key was NOT written anywhere else."
            ) from exc

    def get(self, session_id: str, gateway_id: str) -> str | None:
        keyring = self._backend()
        try:
            return keyring.get_password(self._service, gateway_id) or None
        except Exception as exc:
            raise CredentialError(
                f"The operating system credential store could not be read "
                f"for gateway {gateway_id!r} ({type(exc).__name__})."
            ) from exc

    def delete(self, session_id: str, gateway_id: str) -> None:
        keyring = self._backend()
        try:
            keyring.delete_password(self._service, gateway_id)
        except Exception:
            # Deleting an absent credential is not an error, and the
            # backend's exception type for "not found" is not stable
            # across platforms.
            return


_DEFAULT_STORE: InMemoryCredentialStore | None = None


def default_store() -> InMemoryCredentialStore:
    """Process-wide in-memory store.

    In-memory is the default on purpose. Persistence is opt-in because
    it widens the window in which a credential exists on the machine,
    and that trade is the operator's to make, not a default to inherit.
    """
    global _DEFAULT_STORE
    if _DEFAULT_STORE is None:
        _DEFAULT_STORE = InMemoryCredentialStore()
    return _DEFAULT_STORE


__all__ = [
    "KEYRING_SERVICE",
    "CredentialError",
    "CredentialFingerprint",
    "CredentialStore",
    "InMemoryCredentialStore",
    "KeyringCredentialStore",
    "default_store",
]
