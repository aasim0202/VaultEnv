"""
ui/sidebar.py
=============
Project / environment navigator — a dark glass panel on the left.

Projects are rendered as headers; their environments are indented buttons.
The currently selected environment is highlighted with the accent colour.
Add/delete controls live inline (＋ / ✕) plus a "＋ New Project" footer button.
"""

from __future__ import annotations

import customtkinter as ctk

from . import theme
from . import dialogs


class Sidebar(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, width=260, **theme.glass_panel())
        self.app = app
        self.grid_propagate(False)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        header = ctk.CTkLabel(self, text="📁  Projects", font=theme.font_h2(),
                              text_color=theme.COLOR_TEXT)
        header.grid(row=0, column=0, sticky="w", padx=16, pady=(14, 6))

        self.scroll = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.scroll.grid(row=1, column=0, sticky="nsew", padx=8, pady=4)
        self.scroll.grid_columnconfigure(0, weight=1)

        add_proj = ctk.CTkButton(self, text="＋  New Project",
                                 command=self._new_project, **theme.ghost_button())
        add_proj.grid(row=2, column=0, sticky="ew", padx=12, pady=12)

    # -- rebuild ------------------------------------------------------------
    def render(self) -> None:
        for w in self.scroll.winfo_children():
            w.destroy()

        projects = self.app.vault.list_projects()
        if not projects:
            ctk.CTkLabel(self.scroll, text="No projects yet.\nCreate one below.",
                         font=theme.font_small(), text_color=theme.COLOR_TEXT_DIM,
                         justify="left").grid(row=0, column=0, sticky="w", padx=8, pady=10)
            return

        row = 0
        for project in projects:
            row = self._render_project(project, row)

    def _render_project(self, project, row: int) -> int:
        head = ctk.CTkFrame(self.scroll, fg_color="transparent")
        head.grid(row=row, column=0, sticky="ew", pady=(8, 2))
        head.grid_columnconfigure(0, weight=1)

        name = ctk.CTkLabel(head, text=f"▸ {project.name}", font=theme.font_button(),
                            text_color=theme.COLOR_ACCENT, anchor="w")
        name.grid(row=0, column=0, sticky="w", padx=(6, 0))

        ctk.CTkButton(head, text="＋", width=26, height=24,
                      command=lambda p=project: self._new_env(p),
                      **theme.icon_button()).grid(row=0, column=1, padx=1)
        ctk.CTkButton(head, text="✕", width=26, height=24,
                      command=lambda p=project: self._delete_project(p),
                      **theme.icon_button()).grid(row=0, column=2, padx=(1, 4))
        row += 1

        envs = self.app.vault.list_environments(project.id)
        if not envs:
            ctk.CTkLabel(self.scroll, text="   (no environments)",
                         font=theme.font_small(), text_color=theme.COLOR_TEXT_DIM,
                         anchor="w").grid(row=row, column=0, sticky="ew", padx=18)
            row += 1
            return row

        for env in envs:
            erow = ctk.CTkFrame(self.scroll, fg_color="transparent")
            erow.grid(row=row, column=0, sticky="ew", padx=(14, 2))
            erow.grid_columnconfigure(0, weight=1)

            selected = (env.id == self.app.current_env_id)
            btn = ctk.CTkButton(
                erow, text=f"   {env.name}", anchor="w", height=30,
                command=lambda e=env: self.app.select_environment(e.id, e.project_id),
                fg_color=theme.COLOR_ACCENT if selected else "transparent",
                text_color="#04121a" if selected else theme.COLOR_TEXT,
                hover_color="#33ddff" if selected else "#1f1f1f",
                corner_radius=8, border_width=0, font=theme.font_body(),
            )
            btn.grid(row=0, column=0, sticky="ew")
            ctk.CTkButton(erow, text="✕", width=26, height=26,
                          command=lambda e=env: self._delete_env(e),
                          **theme.icon_button()).grid(row=0, column=1, padx=(2, 2))
            row += 1
        return row

    # -- actions ------------------------------------------------------------
    def _new_project(self) -> None:
        name = dialogs.prompt_text(self.app, "New Project", "Project name",
                                   placeholder="e.g. my-django-app")
        if name:
            pid = self.app.vault.create_project(name)
            self.app.audit.record("create_project", name)
            self.app.refresh_sidebar()
            self.app.toast(f"Project '{name}' created")

    def _new_env(self, project) -> None:
        name = dialogs.prompt_text(
            self.app, f"New Environment in '{project.name}'", "Environment name",
            placeholder="e.g. dev", suggestions=["dev", "staging", "prod"])
        if name:
            self.app.vault.create_environment(project.id, name)
            self.app.audit.record("create_env", f"{project.name}/{name}")
            self.app.refresh_sidebar()
            self.app.toast(f"Environment '{name}' added")

    def _delete_project(self, project) -> None:
        if dialogs.confirm(self.app, "Delete project",
                           f"Delete project '{project.name}' and ALL its "
                           f"environments and secrets?", danger=True):
            self.app.vault.delete_project(project.id)
            self.app.audit.record("delete_project", project.name)
            if self.app.current_project_id == project.id:
                self.app.current_env_id = None
                self.app.current_project_id = None
            self.app.refresh_sidebar()
            self.app.refresh_table()
            self.app.toast(f"Project '{project.name}' deleted")

    def _delete_env(self, env) -> None:
        if dialogs.confirm(self.app, "Delete environment",
                           f"Delete environment '{env.name}' and all its secrets?",
                           danger=True):
            self.app.vault.delete_environment(env.id)
            self.app.audit.record("delete_env", env.name)
            if self.app.current_env_id == env.id:
                self.app.current_env_id = None
            self.app.refresh_sidebar()
            self.app.refresh_table()
            self.app.toast(f"Environment '{env.name}' deleted")
