"""
main.py — VaultEnv entry point.

Startup flow
------------
1. Check whether the vault file exists (~/.vaultenv/vault.db).
2. If not: auto-create it. When DEV_CONFIG is enabled the vault is seeded with
   the dev master password (and optional sample data) and we go straight to the
   unlock screen. Otherwise a "Create Master Password" dialog is shown.
3. If yes: open the existing vault.
4. Launch the GUI (unlock screen first).

Run it with:
    cd vaultenv
    python main.py
"""

from __future__ import annotations

import sys
from pathlib import Path

# Make sibling modules importable whether launched as `python main.py` from
# inside the folder or as `python vaultenv/main.py` from the parent.
sys.path.insert(0, str(Path(__file__).resolve().parent))

import customtkinter as ctk  # noqa: E402

from auth import DEV_CONFIG  # noqa: E402
from vault import Vault, default_vault_path  # noqa: E402
from ui.app import VaultEnvApp  # noqa: E402
from ui import dialogs, theme  # noqa: E402


def _create_master_password(parent) -> tuple[str, str] | None:
    """Production first-run dialog. Returns (username, password) or None."""
    theme.init_fonts()
    username = dialogs.prompt_text(parent, "Create Vault", "Choose a username",
                                   placeholder="your name")
    if not username:
        return None
    password = dialogs.prompt_text(parent, "Create Vault",
                                   "Set a master password (remember it — it cannot be recovered!)")
    if not password:
        return None
    return username, password


def bootstrap_vault() -> Vault | None:
    """Ensure a vault exists; create+seed on first run. Returns an open Vault
    (locked), or None if the user cancelled first-run setup."""
    path = default_vault_path()
    vault = Vault(path)

    if vault.exists():
        vault.open()
        return vault

    # First launch — no vault yet.
    if DEV_CONFIG.get("enabled"):
        vault.initialize(DEV_CONFIG["master_password"], DEV_CONFIG["username"])
        if DEV_CONFIG.get("seed_sample_data"):
            vault.seed_sample_data()
        vault.lock()  # force the user through the unlock screen
        return vault

    # Production path: ask the user to create a master password.
    ctk.set_appearance_mode("dark")
    setup_root = ctk.CTk()
    setup_root.withdraw()
    creds = _create_master_password(setup_root)
    setup_root.destroy()
    if not creds:
        return None
    username, password = creds
    vault.initialize(password, username)
    vault.lock()
    return vault


def main() -> int:
    vault = bootstrap_vault()
    if vault is None:
        print("Vault setup cancelled.")
        return 1
    app = VaultEnvApp(vault)
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
