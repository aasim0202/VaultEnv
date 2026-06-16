"""
ui/dialogs.py
=============
All modal dialogs and the import/export flows:

  * prompt_text / confirm  — small reusable modals
  * SecretDialog           — add / edit a secret (key, value, type dropdown)
  * open_import            — pick a .env file, choose project/env, auto-detect
                             types, import
  * open_export            — write the current environment to a .env file
  * open_audit             — encrypted audit-log viewer
  * open_health            — health-check results for the current environment
"""

from __future__ import annotations

from pathlib import Path
from tkinter import filedialog

import customtkinter as ctk

from . import theme
import health
from vault import SECRET_TYPES, detect_type
from utils.audit import Actions


# ===========================================================================
# Base modal
# ===========================================================================
class ModalBase(ctk.CTkToplevel):
    def __init__(self, app, title: str, width: int = 440, height: int = 300):
        super().__init__(app)
        self.app = app
        self.result = None
        self.title(title)
        self.configure(fg_color=theme.COLOR_BG)
        self.resizable(False, False)

        # Centre over the parent window.
        self.update_idletasks()
        try:
            x = app.winfo_x() + (app.winfo_width() - width) // 2
            y = app.winfo_y() + (app.winfo_height() - height) // 2
        except Exception:
            x = y = 100
        self.geometry(f"{width}x{height}+{max(x, 0)}+{max(y, 0)}")

        self.transient(app)
        self.protocol("WM_DELETE_WINDOW", self._close)
        # grab_set can fail if the window isn't mapped yet on some WMs.
        self.after(60, self._grab)

    def _grab(self):
        try:
            self.grab_set()
        except Exception:
            pass
        self.lift()
        self.focus_force()

    def _close(self):
        try:
            self.grab_release()
        except Exception:
            pass
        self.destroy()

    def _title(self, text: str):
        ctk.CTkLabel(self, text=text, font=theme.font_h2(),
                     text_color=theme.COLOR_ACCENT).pack(anchor="w", padx=22, pady=(18, 8))


# ===========================================================================
# Small reusable dialogs
# ===========================================================================
def prompt_text(app, title, label, initial="", placeholder="", suggestions=None):
    """Modal single-line text prompt. Returns the entered string or None."""
    height = 250 + (44 if suggestions else 0)
    dlg = ModalBase(app, title, 440, height)
    dlg._title(title)

    ctk.CTkLabel(dlg, text=label, font=theme.font_body(),
                 text_color=theme.COLOR_TEXT_DIM).pack(anchor="w", padx=22)
    entry = ctk.CTkEntry(dlg, placeholder_text=placeholder, **theme.entry_style())
    entry.pack(fill="x", padx=22, pady=(4, 10))
    if initial:
        entry.insert(0, initial)

    if suggestions:
        srow = ctk.CTkFrame(dlg, fg_color="transparent")
        srow.pack(fill="x", padx=18)
        for s in suggestions:
            ctk.CTkButton(srow, text=s, width=70, height=26,
                          command=lambda v=s: (entry.delete(0, "end"), entry.insert(0, v)),
                          **theme.icon_button()).pack(side="left", padx=4)

    def ok():
        dlg.result = entry.get().strip() or None
        dlg._close()

    btns = ctk.CTkFrame(dlg, fg_color="transparent")
    btns.pack(side="bottom", fill="x", padx=22, pady=18)
    ctk.CTkButton(btns, text="Cancel", command=dlg._close, **theme.ghost_button()).pack(side="right")
    ctk.CTkButton(btns, text="OK", command=ok, **theme.accent_button()).pack(side="right", padx=8)

    entry.bind("<Return>", lambda _e: ok())
    entry.focus_set()
    app.wait_window(dlg)
    return dlg.result


def confirm(app, title, message, danger=False):
    """Yes/No modal. Returns True if confirmed."""
    dlg = ModalBase(app, title, 440, 230)
    dlg._title(title)
    ctk.CTkLabel(dlg, text=message, font=theme.font_body(), text_color=theme.COLOR_TEXT,
                 wraplength=390, justify="left").pack(anchor="w", padx=22, pady=(0, 8))

    def yes():
        dlg.result = True
        dlg._close()

    btns = ctk.CTkFrame(dlg, fg_color="transparent")
    btns.pack(side="bottom", fill="x", padx=22, pady=18)
    confirm_style = theme.danger_button() if danger else theme.accent_button()
    ctk.CTkButton(btns, text="Cancel", command=dlg._close,
                  **theme.ghost_button()).pack(side="right")
    ctk.CTkButton(btns, text="Delete" if danger else "Confirm", command=yes,
                  **confirm_style).pack(side="right", padx=8)
    app.wait_window(dlg)
    return bool(dlg.result)


# ===========================================================================
# Add / edit secret
# ===========================================================================
class SecretDialog(ModalBase):
    def __init__(self, app, env_id, secret=None):
        super().__init__(app, "Edit Secret" if secret else "Add Secret", 480, 420)
        self.env_id = env_id
        self.secret = secret
        self._title("Edit Secret" if secret else "Add Secret")

        ctk.CTkLabel(self, text="KEY", font=theme.font_small(),
                     text_color=theme.COLOR_TEXT_DIM).pack(anchor="w", padx=22)
        self.key_entry = ctk.CTkEntry(self, placeholder_text="e.g. STRIPE_API_KEY",
                                      **theme.entry_style())
        self.key_entry.pack(fill="x", padx=22, pady=(4, 10))

        ctk.CTkLabel(self, text="VALUE", font=theme.font_small(),
                     text_color=theme.COLOR_TEXT_DIM).pack(anchor="w", padx=22)
        valrow = ctk.CTkFrame(self, fg_color="transparent")
        valrow.pack(fill="x", padx=22, pady=(4, 10))
        self.val_entry = ctk.CTkEntry(valrow, show="•", font=theme.font_mono(),
                                      fg_color=theme.COLOR_PANEL_2,
                                      border_color=theme.COLOR_BORDER, border_width=1,
                                      text_color=theme.COLOR_TEXT, corner_radius=8)
        self.val_entry.pack(side="left", fill="x", expand=True)
        self._shown = False
        self.show_btn = ctk.CTkButton(valrow, text="👁", width=40, command=self._toggle_show,
                                      **theme.icon_button())
        self.show_btn.pack(side="left", padx=(6, 0))

        ctk.CTkLabel(self, text="TYPE", font=theme.font_small(),
                     text_color=theme.COLOR_TEXT_DIM).pack(anchor="w", padx=22)
        typerow = ctk.CTkFrame(self, fg_color="transparent")
        typerow.pack(fill="x", padx=22, pady=(4, 6))
        self.type_var = ctk.StringVar(value=secret.type if secret else "general")
        self.type_menu = ctk.CTkOptionMenu(typerow, values=SECRET_TYPES,
                                           variable=self.type_var, width=200,
                                           **theme.option_menu_style())
        self.type_menu.pack(side="left")
        ctk.CTkButton(typerow, text="Auto-detect", width=110, command=self._auto_detect,
                      **theme.ghost_button()).pack(side="left", padx=8)

        self.error = ctk.CTkLabel(self, text="", font=theme.font_small(),
                                  text_color=theme.COLOR_DANGER)
        self.error.pack(anchor="w", padx=22)

        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(side="bottom", fill="x", padx=22, pady=16)
        ctk.CTkButton(btns, text="Cancel", command=self._close,
                      **theme.ghost_button()).pack(side="right")
        ctk.CTkButton(btns, text="Save", command=self._save,
                      **theme.accent_button()).pack(side="right", padx=8)

        if secret:
            self.key_entry.insert(0, secret.key)
            self.val_entry.insert(0, secret.value)
        self.key_entry.focus_set()
        self.bind("<Return>", lambda _e: self._save())

    def _toggle_show(self):
        self._shown = not self._shown
        self.val_entry.configure(show="" if self._shown else "•")
        self.show_btn.configure(text="🙈" if self._shown else "👁")

    def _auto_detect(self):
        self.type_var.set(detect_type(self.key_entry.get().strip()))

    def _save(self):
        key = self.key_entry.get().strip()
        value = self.val_entry.get()
        type_ = self.type_var.get()
        if not key:
            self.error.configure(text="Key name is required.")
            return
        if self.secret:
            self.app.vault.update_secret(self.secret.id, key, value, type_)
            self.app.audit.record(Actions.EDIT, key)
        else:
            self.app.vault.create_secret(self.env_id, key, value, type_)
            self.app.audit.record(Actions.ADD, key)
        self.app.refresh_table()
        self.app.refresh_sidebar()
        self._close()
        self.app.toast(f"Saved '{key}'")


# ===========================================================================
# .env parsing / writing
# ===========================================================================
def parse_env_text(text: str):
    """Parse .env text into a list of (key, value) tuples."""
    pairs = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if key:
            pairs.append((key, value))
    return pairs


def write_env_text(secrets) -> str:
    lines = ["# Exported by VaultEnv"]
    for s in secrets:
        v = s.value
        if v == "" or any(ch in v for ch in (" ", "#", '"', "'", "\t")):
            v = '"' + v.replace('"', '\\"') + '"'
        lines.append(f"{s.key}={v}")
    return "\n".join(lines) + "\n"


# ===========================================================================
# Import flow
# ===========================================================================
def open_import(app):
    path = filedialog.askopenfilename(
        title="Import .env file",
        filetypes=[(".env / text files", "*.env *.txt *"), ("All files", "*.*")])
    if not path:
        return
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except Exception as exc:
        app.toast(f"Could not read file: {exc}")
        return
    pairs = parse_env_text(text)
    if not pairs:
        app.toast("No KEY=VALUE pairs found in that file.")
        return

    projects = app.vault.list_projects()
    if not projects:
        app.toast("Create a project & environment first.")
        return

    _ImportDialog(app, Path(path).name, pairs, projects)


class _ImportDialog(ModalBase):
    def __init__(self, app, filename, pairs, projects):
        super().__init__(app, "Import .env", 480, 360)
        self.pairs = pairs
        self.projects = projects
        self._title("Import .env")

        ctk.CTkLabel(self, text=f"File: {filename}  ·  {len(pairs)} variables detected",
                     font=theme.font_body(), text_color=theme.COLOR_TEXT).pack(
            anchor="w", padx=22, pady=(0, 10))

        # Project selector
        ctk.CTkLabel(self, text="TARGET PROJECT", font=theme.font_small(),
                     text_color=theme.COLOR_TEXT_DIM).pack(anchor="w", padx=22)
        self._proj_by_name = {p.name: p for p in projects}
        default_proj = None
        if app.current_project_id:
            default_proj = next((p for p in projects if p.id == app.current_project_id), None)
        default_proj = default_proj or projects[0]
        self.proj_var = ctk.StringVar(value=default_proj.name)
        ctk.CTkOptionMenu(self, values=list(self._proj_by_name.keys()),
                          variable=self.proj_var, command=lambda _v: self._reload_envs(),
                          width=300, **theme.option_menu_style()).pack(anchor="w", padx=22, pady=(4, 10))

        ctk.CTkLabel(self, text="TARGET ENVIRONMENT", font=theme.font_small(),
                     text_color=theme.COLOR_TEXT_DIM).pack(anchor="w", padx=22)
        self.env_var = ctk.StringVar(value="")
        self.env_menu = ctk.CTkOptionMenu(self, values=[""], variable=self.env_var,
                                          width=300, **theme.option_menu_style())
        self.env_menu.pack(anchor="w", padx=22, pady=(4, 6))

        self.info = ctk.CTkLabel(self, text="", font=theme.font_small(),
                                 text_color=theme.COLOR_WARN)
        self.info.pack(anchor="w", padx=22)

        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(side="bottom", fill="x", padx=22, pady=16)
        ctk.CTkButton(btns, text="Cancel", command=self._close,
                      **theme.ghost_button()).pack(side="right")
        ctk.CTkButton(btns, text="Import", command=self._do_import,
                      **theme.accent_button()).pack(side="right", padx=8)

        self._reload_envs(select_current=True)

    def _reload_envs(self, select_current=False):
        proj = self._proj_by_name[self.proj_var.get()]
        self._envs = app_envs = self.app.vault.list_environments(proj.id)
        names = [e.name for e in app_envs] or ["(no environments)"]
        self.env_menu.configure(values=names)
        if select_current and self.app.current_env_id:
            cur = next((e for e in app_envs if e.id == self.app.current_env_id), None)
            self.env_var.set(cur.name if cur else names[0])
        else:
            self.env_var.set(names[0])
        if not app_envs:
            self.info.configure(text="This project has no environments — add one first.")
        else:
            self.info.configure(text="")

    def _do_import(self):
        proj = self._proj_by_name[self.proj_var.get()]
        env = next((e for e in self._envs if e.name == self.env_var.get()), None)
        if env is None:
            self.info.configure(text="Pick a valid environment first.")
            return
        count = 0
        for key, value in self.pairs:
            self.app.vault.create_secret(env.id, key, value, detect_type(key))
            count += 1
        self.app.audit.record(Actions.IMPORT, f"{count} vars -> {proj.name}/{env.name}")
        self.app.select_environment(env.id, proj.id)
        self._close()
        self.app.toast(f"Imported {count} secrets into {proj.name}/{env.name}")


# ===========================================================================
# Export flow
# ===========================================================================
def open_export(app):
    if not app.current_env_id:
        app.toast("Select an environment to export.")
        return
    secrets = app.vault.list_secrets(app.current_env_id)
    if not secrets:
        app.toast("This environment has no secrets to export.")
        return
    proj, env = app.current_env_label()
    path = filedialog.asksaveasfilename(
        title="Export .env file", defaultextension=".env",
        initialfile=f"{env}.env",
        filetypes=[(".env files", "*.env"), ("All files", "*.*")])
    if not path:
        return
    try:
        Path(path).write_text(write_env_text(secrets), encoding="utf-8")
    except Exception as exc:
        app.toast(f"Export failed: {exc}")
        return
    app.audit.record(Actions.EXPORT, f"{len(secrets)} vars from {proj}/{env}")
    app.toast(f"Exported {len(secrets)} secrets to {Path(path).name}")


# ===========================================================================
# Audit-log viewer
# ===========================================================================
def open_audit(app):
    dlg = ModalBase(app, "Audit Log", 620, 520)
    dlg._title("📜  Audit Log")
    ctk.CTkLabel(dlg, text="Every view, copy, edit, and delete is timestamped "
                           "and stored encrypted.", font=theme.font_small(),
                 text_color=theme.COLOR_TEXT_DIM, wraplength=560,
                 justify="left").pack(anchor="w", padx=22, pady=(0, 8))

    box = ctk.CTkTextbox(dlg, fg_color=theme.COLOR_PANEL_2, border_color=theme.COLOR_BORDER,
                         border_width=1, text_color=theme.COLOR_TEXT, corner_radius=8,
                         font=theme.font_mono(), wrap="none")
    box.pack(fill="both", expand=True, padx=22, pady=(0, 8))

    entries = app.audit.entries(500)
    if not entries:
        box.insert("end", "  (no audit entries yet)\n")
    for e in entries:
        detail = f"  —  {e['detail']}" if e["detail"] else ""
        box.insert("end", f"{e['ts']}   [{e['action']:<14}]{detail}\n")
    box.configure(state="disabled")

    ctk.CTkButton(dlg, text="Close", command=dlg._close,
                  **theme.ghost_button()).pack(side="bottom", pady=14)


# ===========================================================================
# Health-check results
# ===========================================================================
def open_health(app):
    if not app.current_env_id:
        app.toast("Select an environment to run a health check.")
        return
    secrets = app.vault.list_secrets(app.current_env_id)
    issues = health.analyze_environment(secrets)
    app.audit.record(Actions.HEALTH, f"{len(issues)} issues / {len(secrets)} secrets")

    dlg = ModalBase(app, "Health Check", 560, 480)
    dlg._title("❤  Health Check")
    proj, env = app.current_env_label()
    ctk.CTkLabel(dlg, text=f"{proj} › {env}  ·  {len(secrets)} secrets, "
                           f"{len(issues)} issue(s)", font=theme.font_body(),
                 text_color=theme.COLOR_TEXT).pack(anchor="w", padx=22, pady=(0, 8))

    scroll = ctk.CTkScrollableFrame(dlg, fg_color="transparent")
    scroll.pack(fill="both", expand=True, padx=18, pady=(0, 8))

    if not issues:
        ctk.CTkLabel(scroll, text="✅  All secrets look healthy.",
                     font=theme.font_body(), text_color=theme.COLOR_OK).pack(
            anchor="w", padx=10, pady=12)
    for issue in issues:
        color = theme.COLOR_DANGER if issue["severity"] == "danger" else theme.COLOR_WARN
        icon = "⛔" if issue["severity"] == "danger" else "⚠"
        row = ctk.CTkFrame(scroll, **theme.glass_card())
        row.pack(fill="x", pady=4, padx=4)
        ctk.CTkLabel(row, text=f"{icon}  {issue['key']}", font=theme.font_key(),
                     text_color=color).pack(anchor="w", padx=12, pady=(8, 0))
        ctk.CTkLabel(row, text=issue["message"], font=theme.font_small(),
                     text_color=theme.COLOR_TEXT_DIM).pack(anchor="w", padx=12, pady=(0, 8))

    ctk.CTkButton(dlg, text="Close", command=dlg._close,
                  **theme.ghost_button()).pack(side="bottom", pady=14)
