"""
ui/app.py
=========
Main window + layout manager and the application controller.

Screens
-------
* Unlock screen   — password prompt; 3 failed attempts exits the app.
* Main screen     — top bar (search / type filter / import / export / health /
                    audit / lock), sidebar navigator, secrets table, status bar.

The controller (``VaultEnvApp``) owns the shared services (vault, clipboard,
audit, auto-lock) and the current selection state, and exposes the refresh /
navigation methods the child widgets call.
"""

from __future__ import annotations

import sys

import customtkinter as ctk

from . import theme
from . import dialogs
from .sidebar import Sidebar
from .secrets_table import SecretsTable

from auth import AutoLocker, DEV_CONFIG
from vault import Vault, SECRET_TYPES
from utils.audit import AuditLogger, Actions
from utils.clipboard import ClipboardManager

AUTO_LOCK_SECONDS = 5 * 60      # 5 minutes
CLIPBOARD_CLEAR_SECONDS = 30
MAX_UNLOCK_ATTEMPTS = 3


class VaultEnvApp(ctk.CTk):
    def __init__(self, vault: Vault):
        super().__init__()
        self.vault = vault

        ctk.set_appearance_mode("dark")
        theme.init_fonts()

        self.title("VaultEnv — local secrets manager")
        self.geometry("1120x720")
        self.minsize(900, 560)
        self.configure(fg_color=theme.COLOR_BG)

        # Shared services
        self.clipboard = ClipboardManager(self, timeout=CLIPBOARD_CLEAR_SECONDS)
        self.audit = AuditLogger(self.vault)
        self.autolock = None

        # Selection / view state
        self.current_project_id = None
        self.current_env_id = None
        self.search_query = ""
        self.type_filter = "all"
        self.unlock_attempts = 0

        # Child widgets (created per screen)
        self.sidebar = None
        self.table = None
        self.status_label = None
        self._toast_job = None

        self.protocol("WM_DELETE_WINDOW", self._on_quit)
        self.show_unlock_screen()

    # ======================================================================
    # Screen management
    # ======================================================================
    def _clear(self):
        for w in self.winfo_children():
            w.destroy()

    # -- unlock screen ------------------------------------------------------
    def show_unlock_screen(self):
        if self.autolock:
            self.autolock.stop()
            self.autolock = None
        self._clear()
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)

        card = ctk.CTkFrame(self, **theme.glass_panel())
        card.grid(row=0, column=0)
        card.configure(width=420, height=420)

        ctk.CTkLabel(card, text="🔒", font=(theme.sans(), 52)).pack(pady=(36, 4))
        ctk.CTkLabel(card, text="VaultEnv", font=theme.font_h1(),
                     text_color=theme.COLOR_ACCENT).pack()
        ctk.CTkLabel(card, text=f"Unlock vault for  {self.vault.username()}",
                     font=theme.font_body(), text_color=theme.COLOR_TEXT_DIM).pack(pady=(2, 18))

        self.pw_entry = ctk.CTkEntry(card, show="•", width=300, placeholder_text="Master password",
                                     **theme.entry_style())
        self.pw_entry.pack(pady=(0, 6), padx=40)

        self.unlock_error = ctk.CTkLabel(card, text="", font=theme.font_small(),
                                         text_color=theme.COLOR_DANGER)
        self.unlock_error.pack(pady=(2, 6))

        ctk.CTkButton(card, text="Unlock", width=300, command=self._attempt_unlock,
                      **theme.accent_button()).pack(pady=(2, 14), padx=40)

        self.pw_entry.bind("<Return>", lambda _e: self._attempt_unlock())
        self.after(120, self.pw_entry.focus_set)

    def _attempt_unlock(self):
        password = self.pw_entry.get()
        if self.vault.unlock(password):
            self.unlock_attempts = 0
            self.audit.record(Actions.UNLOCK, "vault unlocked")
            self.build_main_screen()
            return

        self.unlock_attempts += 1
        remaining = MAX_UNLOCK_ATTEMPTS - self.unlock_attempts
        self.pw_entry.delete(0, "end")
        if remaining <= 0:
            self.unlock_error.configure(text="Too many failed attempts. Exiting…")
            self.after(1200, self._force_quit)
        else:
            self.unlock_error.configure(
                text=f"Incorrect password — {remaining} attempt(s) left.")

    # -- main screen --------------------------------------------------------
    def build_main_screen(self):
        self._clear()
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        self._build_topbar()

        body = ctk.CTkFrame(self, fg_color=theme.COLOR_BG)
        body.grid(row=1, column=0, sticky="nsew", padx=12, pady=(0, 6))
        body.grid_columnconfigure(0, weight=0)
        body.grid_columnconfigure(1, weight=1)
        body.grid_rowconfigure(0, weight=1)

        self.sidebar = Sidebar(body, self)
        self.sidebar.grid(row=0, column=0, sticky="nsew", padx=(0, 10))

        self.table = SecretsTable(body, self)
        self.table.grid(row=0, column=1, sticky="nsew")

        # Status bar
        bar = ctk.CTkFrame(self, fg_color=theme.COLOR_BG, height=26)
        bar.grid(row=2, column=0, sticky="ew", padx=16, pady=(0, 6))
        self.status_label = ctk.CTkLabel(bar, text="🔓 Vault unlocked", font=theme.font_small(),
                                         text_color=theme.COLOR_TEXT_DIM, anchor="w")
        self.status_label.pack(side="left")
        ctk.CTkLabel(bar, text=f"Auto-lock in {AUTO_LOCK_SECONDS // 60} min idle",
                     font=theme.font_small(), text_color=theme.COLOR_TEXT_DIM).pack(side="right")

        # Auto-select the first available environment for convenience.
        self._auto_select_first()
        self.refresh_sidebar()
        self.refresh_table()

        # Start the inactivity auto-lock.
        self.autolock = AutoLocker(self, AUTO_LOCK_SECONDS, self.lock_vault)
        self.autolock.start()

    def _build_topbar(self):
        top = ctk.CTkFrame(self, **theme.glass_panel())
        top.grid(row=0, column=0, sticky="ew", padx=12, pady=12)
        top.grid_columnconfigure(2, weight=1)

        ctk.CTkLabel(top, text="🔒 VaultEnv", font=theme.font_h2(),
                     text_color=theme.COLOR_ACCENT).grid(row=0, column=0, padx=(16, 18), pady=12)

        # Search
        self.search_entry = ctk.CTkEntry(top, width=240,
                                         placeholder_text="🔍  Search keys (all projects)…",
                                         **theme.entry_style())
        self.search_entry.grid(row=0, column=1, padx=(0, 10), pady=12)
        self.search_entry.bind("<KeyRelease>", self._on_search)

        # Type filter
        self.type_var = ctk.StringVar(value="all")
        ctk.CTkOptionMenu(top, values=["all"] + SECRET_TYPES, variable=self.type_var,
                          width=140, command=self._on_type_filter,
                          **theme.option_menu_style()).grid(row=0, column=2, sticky="w", pady=12)

        # Right-side action buttons
        actions = ctk.CTkFrame(top, fg_color="transparent")
        actions.grid(row=0, column=3, sticky="e", padx=(0, 12), pady=8)
        ctk.CTkButton(actions, text="📥 Import", width=90,
                      command=lambda: dialogs.open_import(self),
                      **theme.ghost_button()).pack(side="left", padx=4)
        ctk.CTkButton(actions, text="📤 Export", width=90,
                      command=lambda: dialogs.open_export(self),
                      **theme.ghost_button()).pack(side="left", padx=4)
        ctk.CTkButton(actions, text="❤ Health", width=90,
                      command=lambda: dialogs.open_health(self),
                      **theme.ghost_button()).pack(side="left", padx=4)
        ctk.CTkButton(actions, text="📜 Audit", width=90,
                      command=lambda: dialogs.open_audit(self),
                      **theme.ghost_button()).pack(side="left", padx=4)
        ctk.CTkButton(actions, text="🔒 Lock", width=80,
                      command=self.lock_vault,
                      **theme.violet_button()).pack(side="left", padx=4)

    # ======================================================================
    # Controller API (called by child widgets)
    # ======================================================================
    def _auto_select_first(self):
        if self.current_env_id is not None:
            return
        for project in self.vault.list_projects():
            envs = self.vault.list_environments(project.id)
            if envs:
                self.current_project_id = project.id
                self.current_env_id = envs[0].id
                return

    def select_environment(self, env_id, project_id):
        self.current_env_id = env_id
        self.current_project_id = project_id
        # Selecting an environment clears any active search.
        self.search_query = ""
        if hasattr(self, "search_entry"):
            self.search_entry.delete(0, "end")
        self.refresh_sidebar()
        self.refresh_table()

    def current_env_label(self):
        """Return (project_name, env_name) for the current selection."""
        env = self.vault.get_environment(self.current_env_id) if self.current_env_id else None
        if not env:
            return ("VaultEnv", "")
        project = self.vault.get_project(env.project_id)
        return (project.name if project else "?", env.name)

    def add_secret(self):
        if not self.current_env_id:
            self.toast("Select an environment first.")
            return
        dialogs.SecretDialog(self, self.current_env_id)

    def refresh_sidebar(self):
        if self.sidebar:
            self.sidebar.render()

    def refresh_table(self):
        if self.table:
            self.table.render()

    def _on_search(self, _event=None):
        self.search_query = self.search_entry.get()
        self.refresh_table()

    def _on_type_filter(self, value):
        self.type_filter = value
        self.refresh_table()

    def toast(self, message: str):
        if not self.status_label:
            return
        self.status_label.configure(text=message, text_color=theme.COLOR_ACCENT)
        if self._toast_job is not None:
            try:
                self.after_cancel(self._toast_job)
            except Exception:
                pass
        self._toast_job = self.after(
            3500, lambda: self.status_label.configure(
                text="🔓 Vault unlocked", text_color=theme.COLOR_TEXT_DIM))

    # ======================================================================
    # Locking / quitting
    # ======================================================================
    def lock_vault(self):
        self.audit.record(Actions.LOCK, "vault locked")
        if self.autolock:
            self.autolock.stop()
            self.autolock = None
        self.clipboard.clear_now()
        self.vault.lock()
        # Reset transient view state.
        self.search_query = ""
        self.type_filter = "all"
        self.sidebar = None
        self.table = None
        self.status_label = None
        self.show_unlock_screen()

    def _on_quit(self):
        try:
            self.clipboard.clear_now()
            self.vault.close()
        finally:
            self.destroy()

    def _force_quit(self):
        try:
            self.vault.close()
        finally:
            self.destroy()
            sys.exit(0)
