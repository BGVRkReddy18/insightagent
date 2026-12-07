"""In-memory run manager: starts agent runs in background threads and lets many clients
follow the live event stream. Finished runs are also saved to disk by the agent (data/runs)."""
from __future__ import annotations

import json
import threading
import time
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from insightagent.agent.runner import run_agent, runs_dir
from insightagent.config import Settings
from insightagent.data.store import Dataset
from insightagent.llm import get_provider


@dataclass
class LiveRun:
    id: str
    events: list[dict[str, Any]] = field(default_factory=list)
    done: bool = False
    record: dict[str, Any] | None = None
    cond: threading.Condition = field(default_factory=threading.Condition)
    started: float = field(default_factory=time.time)


class RunLimitError(Exception):
    """A user-facing reason why a new live run cannot start now."""


class RunManager:
    def __init__(self, settings: Settings):
        self.s = settings
        self.runs: dict[str, LiveRun] = {}
        self.lock = threading.Lock()
        self.per_ip: dict[tuple[str, date], int] = defaultdict(int)
        self.total_today: dict[date, int] = defaultdict(int)
        self.active = 0

    # ---- limits that protect the free AI quota on a public demo
    def _check_limits(self, ip: str) -> None:
        today = date.today()
        if not self.s.live_runs_enabled:
            raise RunLimitError("Live runs are switched off on this demo. Watch a recorded run instead.")
        if self.active >= self.s.max_concurrent_runs:
            raise RunLimitError("Another analysis is running right now. Please try again in a minute.")
        if self.per_ip[(ip, today)] >= self.s.max_runs_per_ip_per_day:
            raise RunLimitError(f"Daily limit reached ({self.s.max_runs_per_ip_per_day} live runs per visitor). "
                                "Recorded demo runs are always available.")
        if self.total_today[today] >= self.s.max_runs_per_day:
            raise RunLimitError("This demo has used its free AI allowance for today. Recorded runs still work.")

    def start(self, ds: Dataset, question: str, ip: str) -> LiveRun:
        with self.lock:
            self._check_limits(ip)
            today = date.today()
            self.per_ip[(ip, today)] += 1
            self.total_today[today] += 1
            self.active += 1
            live = LiveRun(id=uuid.uuid4().hex[:12])
            self.runs[live.id] = live
            self._gc()
        threading.Thread(target=self._work, args=(live, ds, question), daemon=True).start()
        return live

    def _work(self, live: LiveRun, ds: Dataset, question: str) -> None:
        def on_event(ev: dict[str, Any]) -> None:
            with live.cond:
                live.events.append(ev)
                live.cond.notify_all()

        try:
            provider = get_provider(self.s)
            rec = run_agent(provider, ds, question, settings=self.s, on_event=on_event, run_id=live.id)
            live.record = json.loads(json.dumps(rec.to_dict(), default=str))
        except Exception as e:  # noqa: BLE001 - e.g. missing API key; report it on the stream
            on_event({"seq": len(live.events) + 1, "t": 0, "type": "error", "message": str(e)})
            on_event({"seq": len(live.events) + 1, "t": 0, "type": "done", "status": "failed",
                      "stop_reason": "setup_error", "stats": {}, "error": str(e)})
        finally:
            with live.cond:
                live.done = True
                live.cond.notify_all()
            with self.lock:
                self.active -= 1

    def get(self, run_id: str) -> LiveRun | None:
        return self.runs.get(run_id)

    def wait_events(self, live: LiveRun, after: int, timeout: float = 15.0) -> list[dict[str, Any]]:
        """Return events with index >= after, waiting up to `timeout` seconds for new ones."""
        with live.cond:
            if len(live.events) <= after and not live.done:
                live.cond.wait(timeout)
            return live.events[after:]

    def load_record(self, run_id: str) -> dict[str, Any] | None:
        live = self.runs.get(run_id)
        if live and live.record:
            return live.record
        path = runs_dir(self.s) / f"{run_id}.json"
        if path.exists() and run_id.replace("-", "").isalnum():
            return json.loads(path.read_text(encoding="utf-8"))
        return None

    def _gc(self) -> None:
        cutoff = time.time() - 3 * 3600
        for rid in [r for r, v in self.runs.items() if v.done and v.started < cutoff]:
            self.runs.pop(rid, None)
