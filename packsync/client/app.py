from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
from textual import on
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import Screen
from textual.widgets import Button, Checkbox, DataTable, Footer, Header, Input, Label, Static

from packsync.config import CLIENT_DEFAULTS, load_json_config, save_json
from packsync.client.discovery import discover_instances_dirs, load_instances, Instance
from packsync.client.sync import (
    apply_actions, compare_instance, fetch_manifest, fetch_packs, restore_point,
)


BANNER = r"""
 ____            _     _____
|  _ \ __ _  ___| | __/ ____|_   _ _ __   ___
| |_) / _` |/ __| |/ / (___ | | | | '_ \ / __|
|  __/ (_| | (__|   < \___ \| |_| | | | | (__
|_|   \__,_|\___|_|\_\_____/ \__, |_| |_|\___|
                              |___/
"""


class SetupScreen(Screen):
    CSS = """
    #setup-box { width: 90%; max-width: 90; height: auto; border: round $accent; padding: 1 2; margin: 2 0; }
    #path-input { margin: 1 0; }
    """
    def __init__(self, initial_path: str = "") -> None:
        super().__init__()
        self.initial_path = initial_path

    def compose(self) -> ComposeResult:
        yield Header()
        with Vertical(id="setup-box"):
            yield Static(BANNER, classes="banner")
            yield Label("XMCL instances directory")
            yield Static("PackSync found a possible XMCL directory. Confirm it or enter the path manually.")
            yield Input(value=self.initial_path, placeholder=r"D:\Games\XMCL\instances", id="instances-path")
            with Horizontal():
                yield Button("Confirm directory", variant="primary", id="use-path")
                yield Button("Search again", id="search-path")
        yield Footer()

    @on(Button.Pressed, "#search-path")
    def search_again(self) -> None:
        candidates = discover_instances_dirs()
        if candidates:
            self.query_one("#instances-path", Input).value = str(candidates[0])
        else:
            self.app.notify("No automatic XMCL directory was found.")

    @on(Button.Pressed, "#use-path")
    async def use_path(self) -> None:
        raw = self.query_one("#instances-path", Input).value.strip().strip('"')
        path = Path(raw).expanduser()
        if path.name.casefold() != "instances" and (path / "instances").is_dir():
            path = path / "instances"
        if not path.is_dir():
            self.app.notify("The selected directory does not exist.", severity="error")
            return
        self.app.config["instances_dir"] = str(path.resolve())
        save_json(self.app.config_path, self.app.config)
        self.app.pop_screen()
        await self.app.refresh_inventory()


class PlanScreen(Screen):
    CSS = """
    #plan-list { height: 1fr; border: round $surface; padding: 1; }
    #plan-actions { height: auto; padding: 1 0; }
    .plan-item { margin-bottom: 1; }
    """
    def __init__(self, instance: Instance, manifest: dict[str, Any], actions: list[dict[str, Any]]) -> None:
        super().__init__()
        self.instance = instance
        self.manifest = manifest
        self.actions = actions

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static(f"UPDATE PLAN  /  {self.instance.name}  /  {self.manifest.get('version', '?')}")
        yield Static("Select operations. Local file conflicts are unchecked by default.")
        with VerticalScroll(id="plan-list"):
            for index, item in enumerate(self.actions):
                label = f"[{item['action'].upper()}] {item['path']} — {item['reason']}"
                yield Checkbox(
                    label,
                    value=bool(item.get("selected")),
                    disabled=item["action"] == "conflict_keep",
                    id=f"action-{index}",
                    classes="plan-item",
                )
        with Horizontal(id="plan-actions"):
            yield Button("Apply selected", variant="primary", id="apply-plan", disabled=not self.actions)
            yield Button("Back", id="back-plan")
        yield Footer()

    @on(Button.Pressed, "#back-plan")
    def go_back(self) -> None:
        self.app.pop_screen()

    @on(Button.Pressed, "#apply-plan")
    async def apply_selected(self) -> None:
        selected = []
        for index, item in enumerate(self.actions):
            if self.query_one(f"#action-{index}", Checkbox).value:
                selected.append({**item, "selected": True})
        if not selected:
            self.app.notify("No actions selected.")
            return
        button = self.query_one("#apply-plan", Button)
        button.disabled = True
        try:
            app = self.app
            restorepoint, paths = await apply_actions(
                app.http, app.config["server_url"], app.config.get("token", ""),
                self.instance.path, self.instance.pack_id, self.manifest, selected,
                float(app.config.get("request_timeout_seconds", 30)),
                int(app.config.get("parallel_downloads", 4)),
            )
            installed = sum(item["action"] == "install" for item in selected)
            updated = sum(
                item["action"] == "update" or
                (item["action"] == "conflict" and item.get("remote_hash"))
                for item in selected
            )
            removed = sum(item["action"] == "remove" for item in selected)
            disabled = sum(item["action"] == "disable" for item in selected)
            enabled = sum(item["action"] == "enable" for item in selected)
            kept_conflicts = sum(item["action"] == "conflict_keep" for item in self.actions)
            self.app.notify(
                f"Done: {installed} installed, {updated} updated, {removed} removed, "
                f"{enabled} re-enabled, {disabled} extra mods disabled. "
                f"Kept local conflicts: {kept_conflicts}. Restore point: {restorepoint}",
                timeout=15,
            )
            self.app.pop_screen()
            await self.app.refresh_inventory()
        except Exception as exc:
            self.app.notify(f"Update failed: {exc}", severity="error", timeout=12)
        finally:
            if self.is_mounted:
                button.disabled = False


class RestoreScreen(Screen):
    CSS = """
    #restore-list { height: 1fr; border: round $surface; padding: 1; }
    """
    def __init__(self, instance: Instance, points: list[Path]) -> None:
        super().__init__()
        self.instance = instance
        self.points = points
        self.selected = points[0]

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static(f"RESTORE POINTS / {self.instance.name}")
        with VerticalScroll(id="restore-list"):
            for index, path in enumerate(self.points):
                yield Checkbox(path.name, value=index == 0, id=f"restore-{index}")
        yield Button("Restore selected point", variant="warning", id="restore-now")
        yield Button("Back", id="restore-back")
        yield Footer()

    @on(Button.Pressed, "#restore-back")
    def back(self) -> None:
        self.app.pop_screen()

    @on(Checkbox.Changed)
    def choose_restore(self, event: Checkbox.Changed) -> None:
        if not event.value:
            return
        for index, path in enumerate(self.points):
            checkbox = self.query_one(f"#restore-{index}", Checkbox)
            if checkbox is not event.checkbox:
                checkbox.value = False
            else:
                self.selected = path

    @on(Button.Pressed, "#restore-now")
    def restore_now(self) -> None:
        try:
            restored = restore_point(self.instance.path, self.selected)
            self.app.notify(f"Restored {len(restored)} paths from {self.selected.name}")
            self.app.pop_screen()
        except Exception as exc:
            self.app.notify(f"Restore failed: {exc}", severity="error")


class PackSyncApp(App):
    TITLE = "PackSync"
    SUB_TITLE = "XMCL instance synchronizer"
    CSS = """
    Screen { padding: 1 2; }
    #banner { color: $accent; text-style: bold; }
    #status { height: 3; color: $text-muted; }
    #instances { height: 1fr; border: round $surface; }
    #buttons { height: auto; padding: 1 0; }
    """

    def __init__(self) -> None:
        super().__init__()
        self.config, self.config_path = load_json_config("config.json", CLIENT_DEFAULTS)
        self.instances_dir = Path(self.config["instances_dir"]) if self.config.get("instances_dir") else None
        self.instances: list[Instance] = []
        self.packs: list[dict[str, Any]] = []
        self.selected_instance: Instance | None = None
        self.http = httpx.AsyncClient(follow_redirects=True)

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static(BANNER, id="banner")
        yield Static("Checking XMCL and PackSync server...", id="status")
        yield Input(value=str(self.instances_dir or ""), placeholder="XMCL instances path", id="path-input")
        yield DataTable(id="instances")
        with Horizontal(id="buttons"):
            yield Button("Use path", id="use-path")
            yield Button("Refresh", variant="primary", id="refresh")
            yield Button("Scan selected", id="scan", disabled=True)
            yield Button("Restore point", id="restore", disabled=True)
        yield Footer()

    async def on_mount(self) -> None:
        table = self.query_one("#instances", DataTable)
        table.cursor_type = "row"
        table.add_columns("Local instance", "Pack ID", "Channel", "Server version")
        if not self.instances_dir or not self.instances_dir.is_dir():
            candidates = discover_instances_dirs()
            initial = str(candidates[0]) if candidates else ""
            self.push_screen(SetupScreen(initial))
            return
        await self.refresh_inventory()

    async def on_unmount(self) -> None:
        await self.http.aclose()

    @on(Button.Pressed, "#use-path")
    def choose_path(self) -> None:
        raw = self.query_one("#path-input", Input).value.strip().strip('"')
        path = Path(raw).expanduser()
        if path.name.casefold() != "instances" and (path / "instances").is_dir():
            path = path / "instances"
        if not path.is_dir():
            self.notify("Instances directory not found.", severity="error")
            return
        self.instances_dir = path.resolve()
        self.config["instances_dir"] = str(self.instances_dir)
        save_json(self.config_path, self.config)
        self.run_worker(self.refresh_inventory(), exclusive=True)

    @on(Button.Pressed, "#refresh")
    async def refresh_pressed(self) -> None:
        await self.refresh_inventory()

    async def refresh_inventory(self) -> None:
        status = self.query_one("#status", Static)
        table = self.query_one("#instances", DataTable)
        table.clear()
        if not self.instances_dir or not self.instances_dir.is_dir():
            status.update("Choose a valid instances directory.")
            return
        self.instances = load_instances(self.instances_dir)
        server_error = None
        try:
            timeout = float(self.config.get("request_timeout_seconds", 30))
            self.packs = await fetch_packs(
                self.http, self.config["server_url"], self.config.get("token", ""), timeout
            )
            remote_by_id = {item["pack_id"]: item for item in self.packs}
        except Exception as exc:
            server_error = str(exc)
            remote_by_id = {}
        matched = []
        for instance in self.instances:
            remote = remote_by_id.get(instance.pack_id)
            if remote and remote.get("channel", "stable") == instance.channel:
                matched.append(instance)
                table.add_row(
                    instance.name, instance.pack_id, instance.channel,
                    str(remote.get("version", "?")), key=str(instance.path),
                )
        if server_error:
            status.update(f"Server unavailable: {server_error}  |  Registered locally: {len(self.instances)}")
        else:
            status.update(
                f"Instances: {self.instances_dir}  |  Registered locally: {len(self.instances)}  "
                f"|  Matching server packs: {len(matched)}"
            )
        self.query_one("#scan", Button).disabled = not bool(matched)
        self.query_one("#restore", Button).disabled = not bool(self.instances)
        self.selected_instance = None

    @on(DataTable.RowSelected)
    def row_selected(self, event: DataTable.RowSelected) -> None:
        key = str(event.row_key.value)
        self.selected_instance = next(
            (item for item in self.instances if str(item.path) == key), None
        )
        enabled = self.selected_instance is not None
        self.query_one("#scan", Button).disabled = not enabled
        self.query_one("#restore", Button).disabled = not enabled

    @on(Button.Pressed, "#scan")
    async def scan_selected(self) -> None:
        if not self.selected_instance:
            self.notify("Select an instance first.")
            return
        try:
            manifest = await fetch_manifest(
                self.http, self.config["server_url"], self.config.get("token", ""),
                self.selected_instance.pack_id, self.selected_instance.channel,
                float(self.config.get("request_timeout_seconds", 30)),
            )
            actions = compare_instance(
                self.selected_instance.path, manifest,
                list(self.config.get("excluded_paths", [])),
                bool(self.config.get("auto_disable_extra_mods", True)),
            )
            if not actions:
                self.notify("This instance is already synchronized.")
                return
            self.push_screen(PlanScreen(self.selected_instance, manifest, actions))
        except Exception as exc:
            self.notify(f"Scan failed: {exc}", severity="error", timeout=12)

    @on(Button.Pressed, "#restore")
    def restore_selected(self) -> None:
        if not self.selected_instance:
            return
        root = self.selected_instance.path / "restorepoints"
        points = sorted((item for item in root.iterdir() if item.is_dir()), reverse=True) if root.is_dir() else []
        if not points:
            self.notify("No restore points for this instance.")
            return
        self.push_screen(RestoreScreen(self.selected_instance, points))


def run() -> None:
    PackSyncApp().run()
