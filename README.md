# VaultEnv 🔒

A local, offline, encrypted **secrets / `.env` manager** with a black
glassmorphism GUI. Organise secrets by **project → environment → key/value**,
import and export `.env` files, run health checks, and keep an encrypted audit
log — all stored in a single encrypted SQLite vault on your own machine.

> Nothing ever leaves your computer. There is no network, no cloud, no
> telemetry.

---

## Features

- **Projects & environments** — e.g. `my-django-app` → `dev` / `staging` /
  `prod` (add custom environments too).
- **Encrypted at rest** — every project name, environment name, secret key,
  secret value, type, and audit entry is stored as an encrypted blob in SQLite.
- **Strong key derivation** — PBKDF2-HMAC-SHA256, **600,000** iterations,
  random 16-byte salt. The master password and derived key are never stored.
- **Authenticated encryption** — Fernet (AES-128-CBC + HMAC-SHA256).
- **Auto-lock** after **5 minutes** of inactivity (any mouse/key event resets
  the timer).
- **Clipboard auto-clear** — copied secret values are wiped from the clipboard
  after **30 seconds**.
- **Reveal & auto-hide** — values are masked by default and re-hide **10
  seconds** after being revealed.
- **Secret types** with colour-coded badges: `api_key` (electric blue),
  `database_url` (orange), `jwt_secret` / `oauth_token` (violet),
  `private_key` (red), `general` (grey).
- **Auto-detection on import** — types are guessed from key-name patterns.
- **`.env` import / export**.
- **Health check** — flags empty values, duplicate keys, and weak entropy
  (< 8 chars or all lowercase); private keys get an escalated warning.
- **Audit log** — every view, copy, edit, delete, import, export, lock/unlock
  is timestamped and stored encrypted.
- **Global search** across all projects by key name, plus a type filter.

---

## File layout

```
vaultenv/
  main.py             entry point, startup flow
  auth.py             master password, PBKDF2 key derivation, auto-lock
  vault.py            SQLite + encrypt/decrypt, secret types, auto-detect
  health.py           entropy / validation checks
  ui/
    app.py            main window, layout, controller
    sidebar.py        project/environment navigator
    secrets_table.py  key/value cards with show/hide
    dialogs.py        add/edit/import/export/confirm/audit/health dialogs
    theme.py          black-glassmorphism colours & fonts
  utils/
    clipboard.py      copy + 30s auto-clear
    audit.py          audit log wrapper
  assets/
    icons/            optional icons (emoji fallbacks otherwise)
  requirements.txt
  README.md
```

The vault database lives at **`~/.vaultenv/vault.db`** (created on first run).

---

## Install & run — Lubuntu / LXQt (qterminal)

Open **QTerminal** (Lubuntu's default terminal: *Menu → System Tools →
QTerminal*) and run the commands below. They work the same in any Linux shell
(bash/zsh) — QTerminal is just a terminal emulator.

```bash
# 1. System packages: git, Python, Tk (for the GUI) and a clipboard backend.
#    Tkinter and a clipboard backend are NOT installable via pip — they must
#    come from apt.
sudo apt update
sudo apt install -y git python3 python3-pip python3-venv python3-tk xclip

# 2. Clone the repository
git clone https://github.com/aasim0202/VaultEnv.git
cd VaultEnv

# 3. Create and activate a virtual environment (recommended)
python3 -m venv .venv
source .venv/bin/activate
#    (your prompt should now start with "(.venv)")

# 4. Install the Python dependencies
pip install -r requirements.txt

# 5. Run VaultEnv
python3 main.py
```

On first launch the dev vault is created automatically — log in with username
**`aasim`** / master password **`aasim123$`** (see
[First launch](#first-launch-development-seed) below).

To run it again later, just re-activate the venv and start it:

```bash
cd VaultEnv
source .venv/bin/activate
python3 main.py
```

**Optional — a desktop launcher.** Create
`~/.local/share/applications/vaultenv.desktop` so VaultEnv appears in the
Lubuntu menu (replace `/path/to/VaultEnv` with your clone path):

```ini
[Desktop Entry]
Type=Application
Name=VaultEnv
Comment=Local encrypted secrets manager
Exec=bash -c "cd /path/to/VaultEnv && ./.venv/bin/python main.py"
Icon=dialog-password
Terminal=false
Categories=Utility;Security;
```

### Lubuntu troubleshooting

| Symptom | Fix |
| --- | --- |
| `ModuleNotFoundError: No module named 'tkinter'` | `sudo apt install python3-tk` (it is **not** a pip package). |
| `_tkinter.TclError: no display name and no $DISPLAY` | You're on a headless/SSH session. VaultEnv is a GUI — run it from the Lubuntu desktop, or use SSH `-X` forwarding. |
| Copy button shows "Clipboard unavailable" | `sudo apt install xclip` (or `xsel`), then restart the app. |
| Window looks flat / no blur | Expected. LXQt/LXDE has no compositor; VaultEnv fakes the glass look with layered dark frames and needs **no** compositor. |
| `command not found: python3` | Install it: `sudo apt install python3 python3-pip`. |

---

## Install & run — Windows

Tkinter ships with the python.org Windows installer (make sure "tcl/tk and IDLE"
stays checked during install).

```powershell
git clone https://github.com/aasim0202/VaultEnv.git
cd VaultEnv
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py
```

---

## First launch (development seed)

On first run, if no vault exists, VaultEnv auto-creates one with development
credentials and skips the "Create Master Password" screen, taking you straight
to the unlock prompt:

| Field           | Value       |
| --------------- | ----------- |
| Username        | `aasim`     |
| Master password | `aasim123$` |

A sample `demo-app` project (with `dev` / `staging` / `prod` environments and a
few typed secrets) is also seeded so the UI isn't empty.

These constants live in the **`DEV_CONFIG`** dict at the top of
[`auth.py`](auth.py).

> ⚠️ **Before any production use:** set `DEV_CONFIG["enabled"] = False` (or
> delete the dict's values). With it disabled, first launch shows a real
> "Create Master Password" dialog instead. Then delete the existing
> `~/.vaultenv/vault.db` so a fresh vault is created with *your* password.

After **3 failed unlock attempts the app exits.**

---

## Importing a `.env` file

Click **📥 Import**, choose a `.env` file, pick the target project/environment,
and VaultEnv parses every `KEY=VALUE` line (ignoring comments and blank lines,
stripping `export ` and surrounding quotes) and **auto-detects the type** of
each key:

| Key contains…                 | Detected type  |
| ----------------------------- | -------------- |
| `API_KEY`, `API_TOKEN`        | `api_key`      |
| `DATABASE_URL`, `DB_`         | `database_url` |
| `JWT`, `SECRET_KEY`           | `jwt_secret`   |
| `OAUTH`, `ACCESS_TOKEN`       | `oauth_token`  |
| `PRIVATE_KEY`, `PEM`          | `private_key`  |
| anything else                 | `general`      |

You can override a type any time via the dropdown in the edit dialog.

---

## Security notes & limitations

- The master password **cannot be recovered** — if you forget it, the vault is
  unreadable by design. Delete `~/.vaultenv/vault.db` to start over (losing all
  secrets).
- Fernet uses AES-128. PBKDF2 derives 256 bits of keying material; the spec's
  AES-256 option could be wired in via `cryptography.hazmat` if required.
- Secrets are decrypted into RAM while the vault is unlocked (necessary to
  display/search them). Auto-lock and clipboard-clear reduce the exposure
  window, but RAM is not scrubbed — this is a convenience tool, not a defence
  against a compromised local machine.
- Audit timestamps are stored in plaintext (to allow ordering); the action and
  detail of each entry are encrypted.

---

## License

Provided as-is for local/personal use.
