"""Uygulama bağlamı: yapılandırma, çözümleyici, geçmiş ve süreç motorunu bir araya getirir.

Hem GUI hem CLI aynı bağlamı kullanır.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

from .core import backup
from .core.config import ConfigManager, LoadResult
from .core.history import History
from .core.models import AppItem, Settings, Status
from .core.platform import (
    CheckResult,
    DriveStatus,
    PathResolver,
    check_item,
    current_os,
    drive_status,
)
from .core.runner import LaunchPlan, ProcessRunner, RunnerCallbacks, build_plan

log = logging.getLogger("launcher.context")


@dataclass
class ReloadReport:
    apps: LoadResult
    settings_errors: list[str] = field(default_factory=list)

    @property
    def errors(self) -> list[str]:
        return [*self.settings_errors, *self.apps.errors]

    @property
    def warnings(self) -> list[str]:
        return self.apps.warnings


class AppContext:
    def __init__(self, root: Path, callbacks: RunnerCallbacks | None = None, os_name: str | None = None,
                 app_dir: Path | None = None):
        self.root = root
        # Kod + assets dizini; göreli betik yolları ve ${LAUNCHER} buna göre çözülür.
        self.app_dir = app_dir or root
        self.os_name = os_name or current_os()
        self.data_dir = root / "data"
        self.logs_dir = self.data_dir / "logs"
        example = self.app_dir / "config" / "apps.example.json"
        self.config = ConfigManager(root, example if example.exists() else None)
        self.history = History(self.data_dir / "history.json")
        self.settings: Settings = Settings()
        self.resolver = PathResolver({}, self.os_name, self.app_dir)
        self.items: list[AppItem] = []
        self.items_by_id: dict[str, AppItem] = {}
        self.groups: list = []
        self.runner = ProcessRunner(self.settings, self.logs_dir, self.history, callbacks)
        self.last_report = self.reload()

    def reload(self) -> ReloadReport:
        settings, s_errors = self.config.load_settings()
        self.settings = settings
        self.runner.settings = settings
        self.resolver = PathResolver(settings.drives, self.os_name, self.app_dir)
        apps = self.config.load_apps()
        self.items = apps.items
        self.items_by_id = {i.id: i for i in apps.items}
        self.groups = apps.groups
        report = ReloadReport(apps, s_errors)
        if apps.source == "primary" and not apps.errors:
            try:
                backup.snapshot(self.root)
            except OSError:
                pass
        from . import paths

        if paths.LOCATION_WARNING and paths.LOCATION_WARNING not in apps.warnings:
            apps.warnings.append(paths.LOCATION_WARNING)
        if self.history.load_warning:
            apps.warnings.append(self.history.load_warning)
            self.history.load_warning = None
        for msg in report.errors:
            log.warning("Yapılandırma: %s", msg.replace("\n", " "))
        self.last_report = report
        log.info("Yapılandırma yüklendi: %d öğe (kaynak: %s)", len(self.items), apps.source)
        return report

    def check(self, item: AppItem) -> CheckResult:
        if self.runner.is_running(item.id):
            return CheckResult(Status.RUNNING, Status.RUNNING.label)
        return check_item(item, self.resolver)

    def plan(self, item: AppItem) -> LaunchPlan:
        plan = build_plan(item, self.resolver, self.settings)
        result = check_item(item, self.resolver)
        for w in result.warnings:
            if w not in plan.warnings:
                plan.warnings.append(w)
        return plan

    def drive_statuses(self) -> list[DriveStatus]:
        return [drive_status(spec, self.os_name) for spec in self.settings.drives.values()]
