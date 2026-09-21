#!/usr/bin/python3
"""Root-owned timer publishes a bounded status snapshot, excluding logs and secrets."""

import datetime
import grp
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

DESTINATION = Path("/var/lib/carryscope-monitor/status.json")


def command(argv: list[str]) -> dict[str, object]:
    try:
        result = subprocess.run(
            argv, capture_output=True, text=True, timeout=15, check=False,
            env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C",
                 "SYSTEMD_PAGER": "cat", "SYSTEMD_COLORS": "0"},
        )
        return {"ok": result.returncode == 0, "exit_code": result.returncode,
                "output": result.stdout[:65536], "truncated": len(result.stdout) > 65536}
    except (OSError, subprocess.TimeoutExpired) as error:
        return {"ok": False, "error": type(error).__name__}


def main() -> None:
    disk = shutil.disk_usage("/opt/carryscope")
    memory = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        key, value = line.split(":", 1)
        if key in {"MemTotal", "MemAvailable", "SwapTotal", "SwapFree"}:
            memory[key] = int(value.split()[0]) * 1024
    payload = {
        "schema": "carryscope-host-status-v1",
        "captured_at": datetime.datetime.now(datetime.UTC).isoformat(),
        "stale_after_seconds": 900,
        "load_average": list(os.getloadavg()),
        "disk": {"total": disk.total, "used": disk.used, "free": disk.free},
        "memory_bytes": memory,
        "failed_services": command(["/usr/bin/systemctl", "--failed", "--no-legend", "--plain", "--no-pager"]),
        "timers": command(["/usr/bin/systemctl", "list-timers", "carryscope-*", "--all", "--no-pager"]),
        "containers": command(["/usr/bin/docker", "ps", "-a", "--format",
                               "{{.Names}}\t{{.Image}}\t{{.Status}}"]),
    }
    descriptor, temporary = tempfile.mkstemp(prefix=".status-", dir=DESTINATION.parent)
    try:
        with os.fdopen(descriptor, "w") as stream:
            json.dump(payload, stream, ensure_ascii=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
            os.fchown(stream.fileno(), 0, grp.getgrnam("carryscope-monitor").gr_gid)
            os.fchmod(stream.fileno(), 0o440)
        os.replace(temporary, DESTINATION)
    finally:
        Path(temporary).unlink(missing_ok=True)


if __name__ == "__main__":
    main()
