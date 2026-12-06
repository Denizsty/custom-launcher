"""Canlı kaynak kullanımı, sunucu sağlık kontrolü, otomatik başlatma.

MainWindow'a karıştırılır (mixin); self, MainWindow örneğidir.
"""

from __future__ import annotations
import threading
import time
from .. import strings as T
from ..core.errors import LauncherError
from ..core.monitor import check_health


class MonitorMixin:
    def _monitor_tick(self) -> None:
        now = time.monotonic()
        running = self.ctx.runner.running_ids()
        pids = set()
        for item_id in running:
            card = self.cards.get(item_id)
            pid = self.ctx.runner.pid_of(item_id)
            if card is None or pid is None:
                continue
            pids.add(pid)
            usage = self._sampler.sample(pid)
            card.set_usage(usage.text() if usage else None)
            item = self.ctx.items_by_id.get(item_id)
            profile = item.profile_for(self.ctx.os_name) if item else None
            health = profile.health if profile else None
            if not health:
                continue
            st = self._health.setdefault(item_id, {"next": now + float(health.get("grace", 5)), "fails": 0, "busy": False})
            if st["busy"]:
                continue
            if now < st["next"]:
                if st["fails"] == 0 and card.health_badge.isHidden():
                    card.set_health("wait")
                continue
            st["busy"] = True

            def work(i=item_id, h=dict(health)) -> None:
                ok, msg = check_health(h)
                self._ui_signals.health.emit(i, ok, msg)

            threading.Thread(target=work, daemon=True, name=f"health-{item_id}").start()
        self._sampler.forget(pids)
        if hasattr(self, "_v16"):
            self._enforce_limits()

    def _on_health_result(self, item_id: str, ok: bool, msg: str) -> None:
        st = self._health.get(item_id)
        card = self.cards.get(item_id)
        item = self.ctx.items_by_id.get(item_id)
        profile = item.profile_for(self.ctx.os_name) if item else None
        if st is None or card is None or profile is None or not profile.health or not self.ctx.runner.is_running(item_id):
            return
        health = profile.health
        st["busy"] = False
        st["next"] = time.monotonic() + float(health.get("interval", 10))
        card.set_health("ok" if ok else "bad", msg)
        if ok:
            st["fails"] = 0
            return
        st["fails"] += 1
        limit = int(health.get("max_restarts", 3))
        if health.get("restart") and st["fails"] >= 2 and self._restarts.get(item_id, 0) < limit:
            self._restarts[item_id] = self._restarts.get(item_id, 0) + 1
            self.log_panel.append(item_id, "error", T.MON_HEALTH_RESTART.format(m=msg, n=self._restarts[item_id], t=limit))
            self.notify(item.name, T.MON_HEALTH_RESTART.format(m=msg, n=self._restarts[item_id], t=limit), error=True)
            self._pending_restart.add(item_id)
            self.ctx.runner.stop(item_id)

    def _autostart(self) -> None:
        for item in self.ctx.items:
            if not item.autostart or self.ctx.runner.is_running(item.id):
                continue
            if not self.ctx.check(item).ok:
                self.log_panel.append(item.id, "error", T.MON_AUTOSTART_SKIP)
                continue
            try:
                plan = self.ctx.plan(item)
            except LauncherError:
                continue
            if plan.findings or self.dry_run:
                self.log_panel.append(item.id, "error", T.MON_AUTOSTART_DANGER)
                continue
            self.log_panel.append(item.id, "info", T.MON_AUTOSTART)
            self.ctx.runner.launch(plan)
