"""Measure how long the bench PSU keeps answering after an idle period.

The probe talks to the PSU over its raw SCPI socket and never changes an output.
For every duration it closes the old socket, waits without sending anything, and
then asks ``*IDN?`` again:

* ``fresh`` — the socket is closed before the idle period; a new connection is
  opened afterwards. A failure here means the network interface stopped
  answering.
* ``kept`` — the socket stays open during the idle period. A failure here followed
  by a successful fresh connection means only the TCP connection was closed, not
  the interface.

After the first failure the script retries for ``--recovery-seconds``. If the PSU
comes back, the failing duration is reported together with the recovery time; if
it does not, the run stops and the log says that manual action is required.

The bench DP832 on firmware 00.01.14 periodically dropped off the network; this
probe measured whether idle time triggered the drop. Rigol replaced the LAN
library in 00.01.16 and the bench unit now runs 00.01.22, so this script is a
regression probe: a failure now means the old problem returned or a different
network fault. See references/bench-facts.md.

Examples:
    python psu_idle_probe.py --durations 5,10,20,30,60,120,300,600,900,1800
    python psu_idle_probe.py --mode both --durations 30,60,120 --recovery-seconds 60
"""

from __future__ import annotations

import argparse
import csv
import socket
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

from bench_config import default_config_path, load_bench_config

DEFAULT_DURATIONS = "5,10,20,30,60,120,300,600,900,1800"
DEFAULT_LOG = "psu_idle_probe.csv"
CSV_FIELDS = (
    "timestamp",
    "mode",
    "event",
    "idle_seconds",
    "ok",
    "latency_ms",
    "recovery_seconds",
    "response",
    "error",
)


def default_resource() -> str:
    """Return the PSU resource from the lab inventory."""
    try:
        config = load_bench_config(default_config_path())
        return config.instruments[config.default_for("psu")].resource
    except (OSError, ValueError, KeyError):
        return "TCPIP0::192.168.1.90::5555::SOCKET"


def parse_resource(resource: str) -> tuple[str, int]:
    """Turn a TCPIP SOCKET resource into host and port."""
    if not resource.startswith("TCPIP0::") or not resource.endswith("::SOCKET"):
        message = f"only raw TCPIP SOCKET resources are supported, got {resource!r}"
        raise ValueError(message)
    parts = resource.split("::")
    if len(parts) != 4:
        message = f"cannot parse resource {resource!r}"
        raise ValueError(message)
    return parts[1], int(parts[2])


def query(sock: socket.socket, timeout: float) -> tuple[bool, float, str, str]:
    """Ask *IDN? on an open socket and read one line."""
    started = time.monotonic()
    try:
        sock.settimeout(timeout)
        sock.sendall(b"*IDN?\n")
        data = b""
        while not data.endswith(b"\n") and len(data) < 4096:
            chunk = sock.recv(1024)
            if not chunk:
                break
            data += chunk
        latency = (time.monotonic() - started) * 1000
        text = data.decode("ascii", "replace").strip()
        if not text:
            return False, latency, "", "empty response"
        return True, latency, text, ""
    except (OSError, TimeoutError) as err:
        latency = (time.monotonic() - started) * 1000
        return False, latency, "", f"{type(err).__name__}: {err}"


def connect(host: str, port: int, timeout: float) -> socket.socket:
    """Open a TCP socket with a bounded connect timeout."""
    return socket.create_connection((host, port), timeout=timeout)


def probe_fresh(host: str, port: int, timeout: float) -> tuple[bool, float, str, str]:
    """Open a new connection and query."""
    try:
        sock = connect(host, port, timeout)
    except OSError as err:
        return False, 0.0, "", f"{type(err).__name__}: {err}"
    try:
        return query(sock, timeout)
    finally:
        sock.close()


def check_with_recovery(
    host: str,
    port: int,
    timeout: float,
    recovery_seconds: float,
) -> tuple[bool, float, str, str, float | None]:
    """Query, then retry a fresh connection for up to ``recovery_seconds``."""
    ok, latency, response, error = probe_fresh(host, port, timeout)
    if ok or recovery_seconds <= 0:
        return ok, latency, response, error, None
    started = time.monotonic()
    while time.monotonic() - started < recovery_seconds:
        time.sleep(min(2.0, recovery_seconds))
        ok, latency, response, error = probe_fresh(host, port, timeout)
        if ok:
            return True, latency, response, "", time.monotonic() - started
    return False, latency, "", error, None


def log_row(writer: csv.DictWriter, row: dict[str, object]) -> None:
    """Write one row with a UTC timestamp and flush for background tails."""
    row = {"timestamp": datetime.now(UTC).isoformat(timespec="seconds"), **row}
    writer.writerow(row)
    sys.stdout.write(
        " ".join(
            f"{field}={row[field]}"
            for field in CSV_FIELDS
            if row.get(field) is not None
        )
        + "\n"
    )
    sys.stdout.flush()


def parse_durations(value: str) -> list[float]:
    """Parse a comma-separated list of positive idle durations."""
    durations = [float(item) for item in value.split(",") if item.strip()]
    if not durations or any(duration < 0 for duration in durations):
        message = "durations must be a non-empty list of non-negative seconds"
        raise ValueError(message)
    return sorted(set(durations))


def run_mode(
    writer: csv.DictWriter,
    mode: str,
    host: str,
    port: int,
    timeout: float,
    durations: list[float],
    recovery_seconds: float,
) -> tuple[float | None, float | None, bool]:
    """Run one mode and return (last success, first failure, recovered)."""
    if mode == "kept":
        try:
            sock = connect(host, port, timeout)
        except OSError as err:
            log_row(
                writer,
                {"mode": mode, "event": "baseline", "ok": False, "error": str(err)},
            )
            return None, None, False
        ok, latency, response, error = query(sock, timeout)
        sock.close()
    else:
        ok, latency, response, error = probe_fresh(host, port, timeout)
    log_row(
        writer,
        {
            "mode": mode,
            "event": "baseline",
            "ok": ok,
            "latency_ms": round(latency, 1),
            "response": response,
            "error": error,
        },
    )
    if not ok:
        return None, None, False

    last_success: float | None = 0.0
    for duration in durations:
        log_row(
            writer,
            {
                "mode": mode,
                "event": "idle_start",
                "idle_seconds": duration,
            },
        )
        if mode == "kept":
            try:
                sock = connect(host, port, timeout)
            except OSError as err:
                log_row(
                    writer,
                    {
                        "mode": mode,
                        "event": "idle_end",
                        "idle_seconds": duration,
                        "ok": False,
                        "error": str(err),
                    },
                )
                return last_success, duration, False
            time.sleep(duration)
            ok, latency, response, error = query(sock, timeout)
            sock.close()
        else:
            time.sleep(duration)
            ok, latency, response, error = probe_fresh(host, port, timeout)

        log_row(
            writer,
            {
                "mode": mode,
                "event": "idle_end",
                "idle_seconds": duration,
                "ok": ok,
                "latency_ms": round(latency, 1),
                "response": response,
                "error": error,
            },
        )
        if ok:
            last_success = duration
            continue

        recovered_after = None
        recovered = False
        if recovery_seconds > 0:
            (
                recovered_ok,
                recovered_latency,
                recovered_response,
                recovered_error,
                recovered_after,
            ) = check_with_recovery(host, port, timeout, recovery_seconds)
            recovered = recovered_ok
            log_row(
                writer,
                {
                    "mode": mode,
                    "event": "recovery",
                    "idle_seconds": duration,
                    "ok": recovered_ok,
                    "latency_ms": round(recovered_latency, 1),
                    "recovery_seconds": (
                        None if recovered_after is None else round(recovered_after, 1)
                    ),
                    "response": recovered_response,
                    "error": recovered_error,
                },
            )
        return last_success, duration, recovered

    return last_success, None, True


def main() -> int:
    """Run the idle sweep and print the first failing bracket."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--resource",
        default=default_resource(),
        help="TCPIP SOCKET resource of the PSU (default: lab inventory psu)",
    )
    parser.add_argument(
        "--durations",
        default=DEFAULT_DURATIONS,
        help=f"comma-separated idle seconds (default: {DEFAULT_DURATIONS})",
    )
    parser.add_argument("--connect-timeout", type=float, default=3.0)
    parser.add_argument("--recovery-seconds", type=float, default=30.0)
    parser.add_argument("--mode", choices=("fresh", "kept", "both"), default="fresh")
    parser.add_argument("--log", default=DEFAULT_LOG)
    args = parser.parse_args()

    host, port = parse_resource(args.resource)
    durations = parse_durations(args.durations)
    modes = ("fresh", "kept") if args.mode == "both" else (args.mode,)
    path = Path(args.log)
    new_file = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        if new_file:
            writer.writeheader()
        print(f"PSU {host}:{port}; modes={','.join(modes)}; durations={durations}")
        for mode in modes:
            last_success, first_failure, recovered = run_mode(
                writer,
                mode,
                host,
                port,
                args.connect_timeout,
                durations,
                args.recovery_seconds,
            )
            if first_failure is None:
                print(
                    f"{mode}: no failure up to {durations[-1]} s (last success {last_success})"
                )
            elif recovered:
                print(
                    f"{mode}: first failure after {first_failure} s; "
                    f"last success {last_success} s; recovered automatically"
                )
            else:
                print(
                    f"{mode}: first failure after {first_failure} s; "
                    f"last success {last_success} s; no automatic recovery — manual action required"
                )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
