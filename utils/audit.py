"""
utils/audit.py
==============
Thin wrapper around the vault's encrypted audit log. Every view, copy, edit,
delete (and lock/unlock/import/export) is timestamped and stored encrypted in
SQLite by :class:`vault.Vault`; this module just supplies named action
constants and a convenience reader.
"""

from __future__ import annotations


class Actions:
    """Canonical action names recorded in the audit log."""

    VIEW = "view"
    COPY = "copy"
    ADD = "add"
    EDIT = "edit"
    DELETE = "delete"
    IMPORT = "import"
    EXPORT = "export"
    UNLOCK = "unlock"
    LOCK = "lock"
    CREATE_PROJECT = "create_project"
    DELETE_PROJECT = "delete_project"
    CREATE_ENV = "create_env"
    DELETE_ENV = "delete_env"
    HEALTH = "health_check"


class AuditLogger:
    """Records and reads audit entries through a :class:`vault.Vault`."""

    def __init__(self, vault):
        self.vault = vault

    def record(self, action: str, detail: str = "") -> None:
        # Auditing must never crash the app; swallow errors (e.g. if locked).
        try:
            if not self.vault.locked:
                self.vault.add_audit(action, detail)
        except Exception:
            pass

    def entries(self, limit: int = 300):
        try:
            return self.vault.read_audit(limit)
        except Exception:
            return []
