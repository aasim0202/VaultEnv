"""
ui/secrets_table.py
====================
The main panel: a list of secret "cards" for the selected environment, or a
global search-results view when the search bar has text.

Each card shows:
  * a colour-coded type badge,
  * the key name (monospace), plus a weak-entropy warning when relevant,
  * the value, masked with bullets by default and revealed on click
    (auto-hides again after 10 seconds),
  * per-row actions: reveal (eye), copy, edit, delete.

Reveal/copy/edit/delete are all written to the encrypted audit log.
"""

from __future__ import annotations

import customtkinter as ctk

from . import theme
from . import dialogs
import health
from utils.audit import Actions

REVEAL_SECONDS = 10


class SecretsTable(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color=theme.COLOR_BG, corner_radius=0)
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        # Header row: title on the left, "Add Secret" on the right.
        self.header = ctk.CTkFrame(self, fg_color="transparent")
        self.header.grid(row=0, column=0, sticky="ew", padx=18, pady=(14, 4))
        self.header.grid_columnconfigure(0, weight=1)
        self.title_label = ctk.CTkLabel(self.header, text="VaultEnv",
                                         font=theme.font_h2(), text_color=theme.COLOR_TEXT,
                                         anchor="w")
        self.title_label.grid(row=0, column=0, sticky="w")
        self.add_btn = ctk.CTkButton(self.header, text="＋  Add Secret", width=130,
                                     command=self.app.add_secret, **theme.accent_button())

        self.scroll = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.scroll.grid(row=1, column=0, sticky="nsew", padx=10, pady=(4, 10))
        self.scroll.grid_columnconfigure(0, weight=1)

        self._cards = {}        # secret_id -> widget refs
        self._reveal_jobs = {}  # secret_id -> after id

    # -- render -------------------------------------------------------------
    def render(self) -> None:
        for w in self.scroll.winfo_children():
            w.destroy()
        self._cards = {}
        self._reveal_jobs = {}

        query = (self.app.search_query or "").strip()
        type_filter = self.app.type_filter

        if query:
            self.add_btn.grid_forget()
            self.title_label.configure(text=f"🔍  Search: “{query}”")
            results = self.app.vault.search_secrets(
                query, None if type_filter == "all" else type_filter)
            if not results:
                self._empty("No secrets match your search.")
                return
            for i, (secret, proj, env) in enumerate(results):
                self._card(i, secret, subtitle=f"{proj}  ›  {env}", allow_edit=True)
            return

        if self.app.current_env_id:
            self.add_btn.grid(row=0, column=1, sticky="e")
            proj, env = self.app.current_env_label()
            self.title_label.configure(text=f"{proj}  ›  {env}")
            secrets = self.app.vault.list_secrets(self.app.current_env_id)
            if type_filter != "all":
                secrets = [s for s in secrets if s.type == type_filter]
            if not secrets:
                hint = ("No secrets of this type." if type_filter != "all"
                        else "No secrets yet — click ＋ Add Secret, or import a .env file.")
                self._empty(hint)
                return
            for i, secret in enumerate(secrets):
                self._card(i, secret, allow_edit=True)
            return

        self.add_btn.grid_forget()
        self.title_label.configure(text="VaultEnv")
        self._empty("Select or create a project & environment from the sidebar.")

    def _empty(self, message: str) -> None:
        ctk.CTkLabel(self.scroll, text=message, text_color=theme.COLOR_TEXT_DIM,
                     font=theme.font_body(), justify="center").grid(
            row=0, column=0, pady=48, padx=20)

    # -- card ---------------------------------------------------------------
    def _card(self, row: int, secret, subtitle: str = None, allow_edit: bool = True) -> None:
        card = ctk.CTkFrame(self.scroll, **theme.glass_card())
        card.grid(row=row, column=0, sticky="ew", pady=6, padx=4)
        card.grid_columnconfigure(1, weight=1)

        # Type badge
        color = theme.TYPE_COLORS.get(secret.type, theme.TYPE_COLORS["general"])
        ctk.CTkLabel(card, text=secret.type, fg_color=color, corner_radius=6,
                     text_color="#0a0a0a", font=theme.font_badge(),
                     width=96, height=22).grid(row=0, column=0, padx=(12, 10),
                                                pady=(12, 2), sticky="w")

        # Key name + weakness flag
        keyrow = ctk.CTkFrame(card, fg_color="transparent")
        keyrow.grid(row=0, column=1, sticky="w", pady=(12, 2))
        ctk.CTkLabel(keyrow, text=secret.key, font=theme.font_key(),
                     text_color=theme.COLOR_TEXT).pack(side="left")
        if (secret.value or "").strip() and health.is_weak(secret.value):
            if secret.type == "private_key":
                wtext, wcolor = "⚠ PRIVATE KEY WEAK — rotate!", theme.COLOR_DANGER
            else:
                wtext, wcolor = "⚠ weak", theme.COLOR_WARN
            ctk.CTkLabel(keyrow, text=wtext, font=theme.font_small(),
                         text_color=wcolor).pack(side="left", padx=(10, 0))
        elif not (secret.value or "").strip():
            ctk.CTkLabel(keyrow, text="⚠ empty", font=theme.font_small(),
                         text_color=theme.COLOR_DANGER).pack(side="left", padx=(10, 0))

        # Actions
        actions = ctk.CTkFrame(card, fg_color="transparent")
        actions.grid(row=0, column=2, rowspan=2, padx=(8, 12), pady=8, sticky="e")
        eye = ctk.CTkButton(actions, text="👁", width=36, height=30,
                            command=lambda s=secret: self._toggle(s.id),
                            **theme.icon_button())
        eye.pack(side="left", padx=2)
        ctk.CTkButton(actions, text="📋", width=36, height=30,
                      command=lambda s=secret: self._copy(s),
                      **theme.icon_button()).pack(side="left", padx=2)
        if allow_edit:
            ctk.CTkButton(actions, text="✏", width=36, height=30,
                          command=lambda s=secret: self._edit(s),
                          **theme.icon_button()).pack(side="left", padx=2)
            ctk.CTkButton(actions, text="🗑", width=36, height=30,
                          command=lambda s=secret: self._delete(s),
                          **theme.icon_button()).pack(side="left", padx=2)

        # Value (masked)
        masked = "•" * min(max(len(secret.value), 6), 32)
        value_lbl = ctk.CTkLabel(card, text=masked, font=theme.font_mono(),
                                 text_color=theme.COLOR_TEXT_DIM, anchor="w",
                                 justify="left", wraplength=560)
        value_lbl.grid(row=1, column=0, columnspan=2, sticky="ew", padx=14, pady=(0, 12))

        if subtitle:
            ctk.CTkLabel(card, text=subtitle, font=theme.font_small(),
                         text_color=theme.COLOR_TEXT_DIM, anchor="w").grid(
                row=2, column=0, columnspan=3, sticky="w", padx=14, pady=(0, 10))

        self._cards[secret.id] = {
            "secret": secret, "value_lbl": value_lbl, "eye": eye,
            "masked": masked, "revealed": False,
        }

    # -- row interactions ---------------------------------------------------
    def _toggle(self, secret_id: int) -> None:
        c = self._cards.get(secret_id)
        if not c:
            return
        if c["revealed"]:
            self._hide(secret_id)
            return
        c["value_lbl"].configure(text=c["secret"].value, text_color=theme.COLOR_TEXT)
        c["eye"].configure(text="🙈")
        c["revealed"] = True
        self.app.audit.record(Actions.VIEW, c["secret"].key)
        self._reveal_jobs[secret_id] = self.app.after(
            REVEAL_SECONDS * 1000, lambda: self._hide(secret_id))

    def _hide(self, secret_id: int) -> None:
        c = self._cards.get(secret_id)
        if not c:
            return
        c["value_lbl"].configure(text=c["masked"], text_color=theme.COLOR_TEXT_DIM)
        c["eye"].configure(text="👁")
        c["revealed"] = False
        job = self._reveal_jobs.pop(secret_id, None)
        if job is not None:
            try:
                self.app.after_cancel(job)
            except Exception:
                pass

    def _copy(self, secret) -> None:
        ok, message = self.app.clipboard.copy(secret.value)
        if ok:
            self.app.audit.record(Actions.COPY, secret.key)
        self.app.toast(message)

    def _edit(self, secret) -> None:
        dialogs.SecretDialog(self.app, secret.env_id, secret=secret)

    def _delete(self, secret) -> None:
        if dialogs.confirm(self.app, "Delete secret",
                           f"Delete secret '{secret.key}'?", danger=True):
            self.app.vault.delete_secret(secret.id)
            self.app.audit.record(Actions.DELETE, secret.key)
            self.app.refresh_table()
            self.app.toast(f"Deleted '{secret.key}'")
