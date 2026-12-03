"""Run an end-to-end synthetic benchmark in a temporary directory on the project drive."""
import ctypes
from ctypes import wintypes
from datetime import date
import json
import os
from pathlib import Path
import tempfile
import time
import zipfile

from wellmonitor_bot.journal import connect
from wellmonitor_bot.max_api import MaxError
from wellmonitor_bot.release import App, window
from wellmonitor_bot.synthetic import MockMAX, MockSMTP, created, sample, serve


def peak_rss():
    if os.name != "nt":
        import resource
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024

    class MemoryCounters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
            (name, ctypes.c_size_t) for name in (
                "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage",
                "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage",
            )
        ]
    read = ctypes.WinDLL("psapi").GetProcessMemoryInfo
    read.argtypes = [wintypes.HANDLE, ctypes.POINTER(MemoryCounters), wintypes.DWORD]
    current = ctypes.WinDLL("kernel32").GetCurrentProcess
    current.restype = wintypes.HANDLE
    counters = MemoryCounters()
    counters.cb = ctypes.sizeof(counters)
    if not read(current(), ctypes.byref(counters), counters.cb):
        raise RuntimeError("GetProcessMemoryInfo failed")
    return counters.PeakWorkingSetSize


def run(root):
    started, cpu = time.perf_counter(), time.process_time()
    app = App(root)
    day = date(2026, 12, 3)
    start, end = window(day, app.config)
    max_mock, smtp = MockMAX(app.sources), MockSMTP()
    sources = list(app.sources)
    for index in range(10_005):
        suffix = "Я" * 3900 if index % 20 == 0 else "Температура: 24°"
        max_mock.messages.append(sample(sources[index % 5], f"bench-{index}", start + index * 1000,
                                        f"Синтетическая сводка {index}\n{suffix}\nПроверка кириллицы"))
    max_mock.updates.extend(map(created, max_mock.messages[:100]))
    with serve(max_mock.server()) as max_port, serve(smtp.server()) as smtp_port:
        app.config = app.save({"mock_max": f"http://127.0.0.1:{max_port}", "smtp_port": smtp_port,
                               "mail_mode": "MOCK", "formats": ["zip"]})
        app.connect_max()
        assert app.collector.poll(0) == 100
        max_mock.updates.extend(map(created, max_mock.messages[:100]))
        assert app.collector.poll(0) == 0
        marker = app.journal.cursor(42)
        max_mock.failures.extend([503] * 3)
        try:
            app.collector.poll(0)
        except MaxError as exc:
            assert exc.status == 503
        else:
            raise AssertionError("outage was not observed")
        assert app.journal.cursor(42) == marker
        app.close()
        app = App(root)
        assert app.journal.cursor(42) == marker
        for index in range(0, 100, 5):
            row = max_mock.messages[index]
            row["body"]["text"] = f"Исправлено №{index}\nКириллица"
            max_mock.updates.append({"update_type": "message_edited", "message": row, "timestamp": end + index})
        removed = max_mock.messages[102]
        max_mock.updates.append({"update_type": "message_removed", "chat_id": removed["recipient"]["chat_id"],
                                 "message_id": removed["body"]["mid"], "timestamp": end})
        app.connect_max()
        assert app.collector.poll(0) == 21
        checks = app.reconcile(start, end)
        assert set(checks.values()) == {"API_WINDOW_SCANNED"}, checks
        assert app.report(day, send=True) == "SENT"
        assert app.report(day, send=True) == "SENT" and len(smtp.messages) == 1
        with connect(app.journal.path) as db:
            total, removed = db.execute("SELECT COUNT(*), SUM(deleted) FROM max_message").fetchone()
            edits = db.execute("SELECT COUNT(*) FROM max_message WHERE text LIKE 'Исправлено%'").fetchone()[0]
        assert (total, removed, edits) == (10_005, 1, 20)
        with zipfile.ZipFile(root / "reports" / "MOCK" / str(day) / "archive.zip") as archive:
            manifest = json.loads(archive.read("manifest.json"))
            assert len(manifest["sources"]) == 5 and manifest["total"] == 10_004
            assert "Кириллица" in archive.read("Фаза 1.txt").decode()
        app.close()
    wall, cpu = time.perf_counter() - started, time.process_time() - cpu
    return {"unique_messages": total, "archived": 10_004, "edits": edits, "removed": removed,
            "duplicate_batch_new_revisions": 0, "smtp": len(smtp.messages),
            "http_requests": len(max_mock.calls), "wall_seconds": round(wall, 2),
            "cpu_seconds": round(cpu, 2), "average_cpu_percent_one_core": round(100 * cpu / wall, 2),
            "peak_working_set_mib": round(peak_rss() / 1024**2, 2)}


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="output-pilot-bench-", dir=Path.cwd()) as temp:
        print(json.dumps(run(Path(temp)), indent=2))
