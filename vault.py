"""
vault.py
========
All SQLite persistence plus the encrypt/decrypt helpers.

Everything sensitive (project names, environment names, secret keys, secret
values, secret types, and audit details) is stored as an encrypted Fernet
blob. The only plaintext stored is:

  * the random salt (not secret),
  * the verifier token (ciphertext of a known constant, used to check the
    master password),
  * the username (used to greet the user on the unlock screen),
  * audit timestamps (kept plaintext so the log can be ordered without
    decrypting every row).

Because names/keys are encrypted, listing and searching decrypt rows into
in-memory model objects and filter there. For a personal vault this is
perfectly fast.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Tuple

from cryptography.fernet import Fernet, InvalidToken

from auth import derive_key, generate_salt


# ---------------------------------------------------------------------------
# Secret types + auto-detection
# ---------------------------------------------------------------------------
SECRET_TYPES = [
    "api_key",
    "database_url",
    "jwt_secret",
    "oauth_token",
    "private_key",
    "general",
]


def detect_type(key: str) -> str:
    """Guess a secret's type from its key name (used on .env import)."""
    k = (key or "").upper()
    if "API_KEY" in k or "API_TOKEN" in k:
        return "api_key"
    if "DATABASE_URL" in k or "DB_" in k:
        return "database_url"
    if "JWT" in k or "SECRET_KEY" in k:
        return "jwt_secret"
    if "OAUTH" in k or "ACCESS_TOKEN" in k:
        return "oauth_token"
    if "PRIVATE_KEY" in k or "PEM" in k:
        return "private_key"
    return "general"


# ---------------------------------------------------------------------------
# Model objects
# ---------------------------------------------------------------------------
@dataclass
class Project:
    id: int
    name: str
    created_at: str


@dataclass
class Environment:
    id: int
    project_id: int
    name: str
    created_at: str


@dataclass
class Secret:
    id: int
    env_id: int
    key: str
    value: str
    type: str
    created_at: str
    updated_at: str


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
_VERIFIER_PLAINTEXT = b"VAULTENV_VERIFIER_V1"
_SCHEMA_VERSION = b"1"


def default_vault_path() -> Path:
    """~/.vaultenv/vault.db using pathlib (cross-platform)."""
    return Path.home() / ".vaultenv" / "vault.db"


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class Vault:
    """Encrypted SQLite vault. Construct, then ``initialize`` or ``open``."""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self._conn: Optional[sqlite3.Connection] = None
        self._fernet: Optional[Fernet] = None

    # -- lifecycle ----------------------------------------------------------
    def exists(self) -> bool:
        return self.db_path.exists()

    @property
    def locked(self) -> bool:
        return self._fernet is None

    def _connect(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path))
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")

    def _create_schema(self) -> None:
        c = self._conn
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS meta (
                name  TEXT PRIMARY KEY,
                value BLOB NOT NULL
            );
            CREATE TABLE IF NOT EXISTS projects (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                name       BLOB NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS environments (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER NOT NULL,
                name       BLOB NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS secrets (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                env_id     INTEGER NOT NULL,
                key_enc    BLOB NOT NULL,
                value_enc  BLOB NOT NULL,
                type_enc   BLOB NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(env_id) REFERENCES environments(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS audit_log (
                id        INTEGER PRIMARY KEY AUTOINCREMENT,
                ts        TEXT NOT NULL,
                entry_enc BLOB NOT NULL
            );
            """
        )
        c.commit()

    def initialize(self, master_password: str, username: str) -> None:
        """Create a brand-new vault. Leaves the vault UNLOCKED so the caller
        can optionally seed data; call ``lock()`` afterwards."""
        self._connect()
        self._create_schema()

        salt = generate_salt()
        key = derive_key(master_password, salt)
        fernet = Fernet(key)

        self._set_meta("salt", salt)
        self._set_meta("verifier", fernet.encrypt(_VERIFIER_PLAINTEXT))
        self._set_meta("username", username.encode("utf-8"))
        self._set_meta("version", _SCHEMA_VERSION)
        self._conn.commit()

        self._fernet = fernet

    def open(self) -> None:
        """Open an existing vault file (still locked until ``unlock``)."""
        self._connect()

    def unlock(self, master_password: str) -> bool:
        """Try to unlock with ``master_password``. Returns True on success."""
        if self._conn is None:
            self._connect()
        salt = self._get_meta("salt")
        verifier = self._get_meta("verifier")
        if salt is None or verifier is None:
            return False
        try:
            fernet = Fernet(derive_key(master_password, salt))
            if fernet.decrypt(verifier) != _VERIFIER_PLAINTEXT:
                return False
        except (InvalidToken, Exception):
            return False
        self._fernet = fernet
        return True

    def lock(self) -> None:
        self._fernet = None

    def close(self) -> None:
        self.lock()
        if self._conn is not None:
            try:
                self._conn.close()
            finally:
                self._conn = None

    # -- meta / crypto helpers ---------------------------------------------
    def _set_meta(self, name: str, value: bytes) -> None:
        self._conn.execute(
            "INSERT OR REPLACE INTO meta(name, value) VALUES (?, ?)", (name, value)
        )

    def _get_meta(self, name: str) -> Optional[bytes]:
        row = self._conn.execute(
            "SELECT value FROM meta WHERE name = ?", (name,)
        ).fetchone()
        return bytes(row["value"]) if row else None

    def username(self) -> str:
        raw = self._get_meta("username") if self._conn else None
        return raw.decode("utf-8") if raw else "vault"

    def _require(self) -> None:
        if self._fernet is None:
            raise RuntimeError("Vault is locked")

    def _enc(self, plaintext: str) -> bytes:
        self._require()
        return self._fernet.encrypt(plaintext.encode("utf-8"))

    def _dec(self, token: bytes) -> str:
        self._require()
        return self._fernet.decrypt(bytes(token)).decode("utf-8")

    # -- projects -----------------------------------------------------------
    def create_project(self, name: str) -> int:
        cur = self._conn.execute(
            "INSERT INTO projects(name, created_at) VALUES (?, ?)",
            (self._enc(name), _now()),
        )
        self._conn.commit()
        return cur.lastrowid

    def get_project(self, project_id: int) -> Optional[Project]:
        row = self._conn.execute(
            "SELECT * FROM projects WHERE id = ?", (project_id,)
        ).fetchone()
        if not row:
            return None
        return Project(row["id"], self._dec(row["name"]), row["created_at"])

    def list_projects(self) -> List[Project]:
        rows = self._conn.execute("SELECT * FROM projects").fetchall()
        projects = [Project(r["id"], self._dec(r["name"]), r["created_at"]) for r in rows]
        projects.sort(key=lambda p: p.name.lower())
        return projects

    def delete_project(self, project_id: int) -> None:
        self._conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
        self._conn.commit()

    # -- environments -------------------------------------------------------
    def create_environment(self, project_id: int, name: str) -> int:
        cur = self._conn.execute(
            "INSERT INTO environments(project_id, name, created_at) VALUES (?, ?, ?)",
            (project_id, self._enc(name), _now()),
        )
        self._conn.commit()
        return cur.lastrowid

    def get_environment(self, env_id: int) -> Optional[Environment]:
        row = self._conn.execute(
            "SELECT * FROM environments WHERE id = ?", (env_id,)
        ).fetchone()
        if not row:
            return None
        return Environment(row["id"], row["project_id"], self._dec(row["name"]), row["created_at"])

    def list_environments(self, project_id: int) -> List[Environment]:
        rows = self._conn.execute(
            "SELECT * FROM environments WHERE project_id = ? ORDER BY id", (project_id,)
        ).fetchall()
        return [
            Environment(r["id"], r["project_id"], self._dec(r["name"]), r["created_at"])
            for r in rows
        ]

    def delete_environment(self, env_id: int) -> None:
        self._conn.execute("DELETE FROM environments WHERE id = ?", (env_id,))
        self._conn.commit()

    # -- secrets ------------------------------------------------------------
    def _row_to_secret(self, r: sqlite3.Row) -> Secret:
        return Secret(
            id=r["id"],
            env_id=r["env_id"],
            key=self._dec(r["key_enc"]),
            value=self._dec(r["value_enc"]),
            type=self._dec(r["type_enc"]),
            created_at=r["created_at"],
            updated_at=r["updated_at"],
        )

    def create_secret(self, env_id: int, key: str, value: str, type_: str = "general") -> int:
        now = _now()
        cur = self._conn.execute(
            "INSERT INTO secrets(env_id, key_enc, value_enc, type_enc, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (env_id, self._enc(key), self._enc(value), self._enc(type_), now, now),
        )
        self._conn.commit()
        return cur.lastrowid

    def update_secret(self, secret_id: int, key: str, value: str, type_: str) -> None:
        self._conn.execute(
            "UPDATE secrets SET key_enc = ?, value_enc = ?, type_enc = ?, updated_at = ? "
            "WHERE id = ?",
            (self._enc(key), self._enc(value), self._enc(type_), _now(), secret_id),
        )
        self._conn.commit()

    def get_secret(self, secret_id: int) -> Optional[Secret]:
        row = self._conn.execute(
            "SELECT * FROM secrets WHERE id = ?", (secret_id,)
        ).fetchone()
        return self._row_to_secret(row) if row else None

    def list_secrets(self, env_id: int) -> List[Secret]:
        rows = self._conn.execute(
            "SELECT * FROM secrets WHERE env_id = ?", (env_id,)
        ).fetchall()
        secrets = [self._row_to_secret(r) for r in rows]
        secrets.sort(key=lambda s: s.key.lower())
        return secrets

    def delete_secret(self, secret_id: int) -> None:
        self._conn.execute("DELETE FROM secrets WHERE id = ?", (secret_id,))
        self._conn.commit()

    def search_secrets(
        self, query: str, type_filter: Optional[str] = None
    ) -> List[Tuple[Secret, str, str]]:
        """Search secret keys across ALL projects/environments.

        Returns a list of ``(Secret, project_name, environment_name)`` tuples.
        """
        rows = self._conn.execute(
            """
            SELECT s.*, e.name AS env_name_enc, p.name AS proj_name_enc
            FROM secrets s
            JOIN environments e ON s.env_id = e.id
            JOIN projects p ON e.project_id = p.id
            """
        ).fetchall()
        q = (query or "").lower().strip()
        out: List[Tuple[Secret, str, str]] = []
        for r in rows:
            secret = self._row_to_secret(r)
            if q and q not in secret.key.lower():
                continue
            if type_filter and secret.type != type_filter:
                continue
            out.append((secret, self._dec(r["proj_name_enc"]), self._dec(r["env_name_enc"])))
        out.sort(key=lambda t: (t[1].lower(), t[2].lower(), t[0].key.lower()))
        return out

    # -- audit log ----------------------------------------------------------
    def add_audit(self, action: str, detail: str = "") -> None:
        entry = json.dumps({"action": action, "detail": detail})
        self._conn.execute(
            "INSERT INTO audit_log(ts, entry_enc) VALUES (?, ?)",
            (_now(), self._enc(entry)),
        )
        self._conn.commit()

    def read_audit(self, limit: int = 300) -> List[dict]:
        rows = self._conn.execute(
            "SELECT ts, entry_enc FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        out = []
        for r in rows:
            try:
                data = json.loads(self._dec(r["entry_enc"]))
            except Exception:
                data = {"action": "?", "detail": "<corrupt>"}
            out.append({"ts": r["ts"], "action": data.get("action", "?"),
                        "detail": data.get("detail", "")})
        return out

    # -- dev seed -----------------------------------------------------------
    def seed_sample_data(self) -> None:
        """Populate a demo project so the UI isn't empty on first run."""
        self._require()
        pid = self.create_project("demo-app")
        dev = self.create_environment(pid, "dev")
        self.create_environment(pid, "staging")
        self.create_environment(pid, "prod")

        samples = [
            ("DATABASE_URL", "postgres://user:pass@localhost:5432/demo"),
            ("STRIPE_API_KEY", "sk_test_51JxAbCdEf0123456789ABCDEFxyz"),
            ("JWT_SECRET", "s3cr3t-signing-key-please-rotate-9f2a"),
            ("GITHUB_OAUTH_TOKEN", "gho_16C7e42F292c6912E7710c8388XYZ"),
            ("DEBUG", "true"),  # intentionally weak -> demonstrates health check
        ]
        for key, value in samples:
            self.create_secret(dev, key, value, detect_type(key))
