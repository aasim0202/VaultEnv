"""
auth.py
=======
Master-password handling, key derivation, and the auto-lock (inactivity)
manager.

Security design
---------------
* The raw master password and the derived key are NEVER written to disk.
* A random 16-byte salt is generated on first launch and stored in the vault
  header (the ``meta`` table). Salts are not secret.
* The encryption key is derived with PBKDF2-HMAC-SHA256 using 600,000
  iterations and the stored salt. The 32-byte output is base64-url encoded so
  it can be used directly as a Fernet key (AES-128-CBC + HMAC-SHA256 authn).
* Unlocking is verified by attempting to decrypt a known "verifier" token; a
  wrong password raises ``InvalidToken`` rather than silently producing
  garbage.
"""

from __future__ import annotations

import base64
import os
import time

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC


# ---------------------------------------------------------------------------
# DEVELOPMENT SEED CONFIG
# ---------------------------------------------------------------------------
# These values exist purely for local development convenience: on first launch
# the vault is auto-created with this username + master password and the
# "Create Master Password" screen is skipped.
#
#   >>> REMOVE / SET enabled=False BEFORE ANY PRODUCTION USE <<<
#
# When ``enabled`` is False, first launch shows a real "Create Master Password"
# dialog instead of using these constants.
DEV_CONFIG = {
    "enabled": True,
    "username": "aasim",
    "master_password": "aasim123$",
    "seed_sample_data": True,
}


# ---------------------------------------------------------------------------
# Key-derivation parameters
# ---------------------------------------------------------------------------
PBKDF2_ITERATIONS = 600_000
SALT_SIZE = 16          # bytes
KEY_LENGTH = 32         # bytes -> 256 bits of keying material for Fernet


def generate_salt() -> bytes:
    """Return a fresh cryptographically-random salt."""
    return os.urandom(SALT_SIZE)


def derive_key(password: str, salt: bytes) -> bytes:
    """
    Derive a Fernet-compatible key from ``password`` and ``salt``.

    Returns a url-safe base64 encoded 32-byte key, ready to hand to
    ``cryptography.fernet.Fernet``.
    """
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=KEY_LENGTH,
        salt=salt,
        iterations=PBKDF2_ITERATIONS,
    )
    raw = kdf.derive(password.encode("utf-8"))
    return base64.urlsafe_b64encode(raw)


class AutoLocker:
    """
    Locks the vault after a period of user inactivity.

    Any mouse motion, button press, key press, or scroll-wheel event resets the
    idle timer. A lightweight 1-second poll compares ``monotonic`` time against
    the last-activity stamp and fires ``on_timeout`` once the threshold is
    crossed.

    The class is deliberately tolerant: after ``stop()`` the bound event
    handlers become no-ops, so leftover ``bind_all`` callbacks cannot trigger a
    spurious lock.
    """

    _ACTIVITY_EVENTS = ("<Any-KeyPress>", "<Motion>", "<Button>", "<MouseWheel>")

    def __init__(self, widget, timeout_seconds: int, on_timeout):
        self.widget = widget
        self.timeout = timeout_seconds
        self.on_timeout = on_timeout
        self._active = False
        self._last = time.monotonic()
        self._after_id = None

    def start(self) -> None:
        self._active = True
        self._last = time.monotonic()
        for seq in self._ACTIVITY_EVENTS:
            # add="+" keeps any existing bindings intact.
            self.widget.bind_all(seq, self._on_activity, add="+")
        self._schedule()

    def _on_activity(self, _event=None) -> None:
        if self._active:
            self._last = time.monotonic()

    def _schedule(self) -> None:
        if self._active:
            self._after_id = self.widget.after(1000, self._tick)

    def _tick(self) -> None:
        if not self._active:
            return
        if (time.monotonic() - self._last) >= self.timeout:
            self.stop()
            self.on_timeout()
            return
        self._schedule()

    def stop(self) -> None:
        self._active = False
        if self._after_id is not None:
            try:
                self.widget.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None
