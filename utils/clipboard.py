"""
utils/clipboard.py
==================
Copy-to-clipboard with automatic wipe.

After a secret value is copied, the clipboard is scheduled to be cleared after
``timeout`` seconds (default 30). The wipe only happens if the clipboard still
contains the copied value, so we never clobber something the user copied
afterwards. Scheduling uses the Tk ``after`` loop so everything stays on the
main thread.
"""

from __future__ import annotations

import pyperclip


class ClipboardManager:
    def __init__(self, root, timeout: int = 30):
        self.root = root
        self.timeout = timeout
        self._after_id = None
        # Probe whether a clipboard backend is actually available. On a bare
        # Linux box pyperclip needs xclip/xsel; if missing, paste() raises.
        self.available = True
        try:
            pyperclip.paste()
        except Exception:
            self.available = False

    def copy(self, text: str):
        """Copy ``text`` and schedule an auto-clear.

        Returns ``(ok: bool, message: str)``.
        """
        if not self.available:
            return False, "Clipboard unavailable (install xclip/xsel on Linux)"
        try:
            pyperclip.copy(text)
        except Exception as exc:  # pragma: no cover - platform dependent
            self.available = False
            return False, f"Clipboard error: {exc}"

        if self._after_id is not None:
            try:
                self.root.after_cancel(self._after_id)
            except Exception:
                pass
        self._after_id = self.root.after(self.timeout * 1000,
                                          lambda: self._clear_if_unchanged(text))
        return True, f"Copied — clears in {self.timeout}s"

    def clear_now(self) -> None:
        if not self.available:
            return
        try:
            pyperclip.copy("")
        except Exception:
            pass
        if self._after_id is not None:
            try:
                self.root.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None

    def _clear_if_unchanged(self, expected: str) -> None:
        self._after_id = None
        try:
            if pyperclip.paste() == expected:
                pyperclip.copy("")
        except Exception:
            pass
