"""Netflix's published Gradient2 limiter as a controller for one backend (E20, docs/24).

The limit is computed by the unmodified Java library (concurrency-limits 0.5.4) in a child process,
experiments/Gradient2Sidecar.java. This module follows the gateway's per-call trace and passes on what the
library would see in a Java service: when the call was admitted, how long it took from admission to
completion, and how many calls were in flight when it was admitted. Waiting at the gateway is not part of
the latency, as with the library's own limiters. Each new limit is installed as the backend's cap.

Needs a JDK and the jars in .tools/java (not in git): core-0.5.4.jar from Maven Central
(com.netflix.concurrency-limits:concurrency-limits-core) and slf4j-api-1.7.36.jar.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
TIERED = {"interactive": 8.0, "batch": 5.0, "background": 1.0}


class Gradient2:
    """The library in a child process; `limit` after each completed call."""

    def __init__(self, mode: str = "window", low: int = 1, high: int = 32, tools: Path = ROOT / ".tools/java") -> None:
        java = next(tools.glob("jdk*/Contents/Home/bin/java"), None) or next(tools.glob("jdk*/bin/java"))
        jars = os.pathsep.join(str(j) for j in sorted(tools.glob("*.jar")))
        self.p = subprocess.Popen([str(java), "-cp", jars, str(ROOT / "experiments/Gradient2Sidecar.java"),
                                   mode, str(low), str(high)],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1)

    def on_call(self, start_ns: int, rtt_ns: int, in_flight: int) -> int:
        assert self.p.stdin and self.p.stdout
        self.p.stdin.write(f"{start_ns} {rtt_ns} {in_flight}\n")
        line = self.p.stdout.readline()
        if not line:
            raise RuntimeError("the Java process ended")
        return int(line)

    def close(self) -> None:
        assert self.p.stdin
        self.p.stdin.close()
        self.p.wait(timeout=10)


def sample(row: dict) -> tuple[int, int, int]:
    """(admission time, admission to completion, calls in flight at admission) of one trace row."""
    start = row["ts_ns"] + int((row["serialize_ms"] + row["queue_ms"]) * 1e6)
    return start, int(row["exec_ms"] * 1e6), row["in_flight"]


def follow(path: Path, poll: float = .02) -> Iterator[dict]:
    """Complete rows of a growing JSONL file."""
    while not path.exists():
        time.sleep(poll)
    with open(path) as f:
        part = ""
        while True:
            part += f.readline()
            if part.endswith("\n"):
                yield json.loads(part)
                part = ""
            else:
                time.sleep(poll)


def run(proxy: str, trace: Path, log_path: Path, weights: dict[str, float], backend: str = "postgres",
        mode: str = "window", low: int = 1, high: int = 32) -> None:
    lib, cap = Gradient2(mode, low, high), None
    with open(log_path, "w", buffering=1) as log, httpx.Client(timeout=5.0) as client:
        def install(new: int) -> None:
            payload = {"qos_enabled": True, "weights": weights, "caps": {backend: new}}
            client.post(f"{proxy}/control/config", json=payload).raise_for_status()
            log.write(json.dumps({"ts": round(time.time(), 3), "applied": payload}) + "\n")
        install(high)
        cap = high
        for row in follow(trace):
            if row["backend_id"] != backend or row["in_flight"] is None:
                continue
            new = lib.on_call(*sample(row))
            if new != cap:
                install(new)
                cap = new


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--proxy", required=True)
    p.add_argument("--trace", type=Path, required=True)
    p.add_argument("--log", type=Path, required=True)
    p.add_argument("--mode", choices=["call", "window"], default="window")
    a = p.parse_args()
    run(a.proxy, a.trace, a.log, TIERED, mode=a.mode)


if __name__ == "__main__":
    main()
