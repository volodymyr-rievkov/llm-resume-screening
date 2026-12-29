"""Start, stop and check the two services in the background; see specs/resume-screening-prototype/ui.md section 12."""

import argparse
import contextlib
import json
import os
import shutil
import socket
import subprocess
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from urllib.request import urlopen

import psutil
from dotenv import dotenv_values

ROOT = Path(__file__).parents[1]
READY_SECONDS = 30
STOP_SECONDS = 5
POLL_SECONDS = 0.3
LOG_LINES = 20


@dataclass(frozen=True, slots=True)
class Service:
    name: str
    command: Sequence[str]
    cwd: Path
    url: str
    ready_path: str

    @property
    def record(self) -> Path:
        return ROOT / "data" / "run" / f"{self.name}.json"

    @property
    def log(self) -> Path:
        return self.record.with_suffix(".log")


def load_services() -> list[Service]:
    env = {**dotenv_values(ROOT / ".env"), **os.environ}
    backend_url = env.get("BACKEND_URL") or "http://127.0.0.1:8000"
    frontend_url = f"http://127.0.0.1:{env.get('FRONTEND_PORT') or 5173}"
    address = urlsplit(backend_url)
    app = ["llm_resume_screening.api.app:create_app", "--factory"]
    listen = ["--host", str(address.hostname), "--port", str(address.port or 80)]
    return [
        Service("backend", [sys.executable, "-m", "uvicorn", *app, *listen], ROOT, backend_url, "/api/config"),
        Service("frontend", [shutil.which("npm") or "npm", "run", "dev"], ROOT / "frontend", frontend_url, "/"),
    ]


def _running(service: Service) -> psutil.Process | None:
    """The recorded process; another one that reuses its pid does not count."""
    try:
        record = json.loads(service.record.read_text(encoding="utf-8"))
        process = psutil.Process(record["pid"])
        return process if process.create_time() == record["create_time"] else None
    except (FileNotFoundError, psutil.NoSuchProcess):
        return None


def _port_taken(url: str) -> bool:
    address = urlsplit(url)
    with socket.socket() as connection:
        connection.settimeout(1)
        return connection.connect_ex((address.hostname, address.port or 80)) == 0


def _answers(url: str) -> bool:
    try:
        with urlopen(url, timeout=2):  # noqa: S310 - the address of our own service
            return True
    except OSError:
        return False


def _detached() -> dict[str, Any]:
    """Options that keep the service alive after this script and its terminal."""
    if sys.platform == "win32":
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW}
    return {"start_new_session": True}


def _launch(service: Service) -> "subprocess.Popen[bytes]":
    service.log.parent.mkdir(parents=True, exist_ok=True)
    with service.log.open("wb") as log:
        started = subprocess.Popen(  # noqa: S603 - a fixed command
            service.command,
            cwd=service.cwd,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            **_detached(),
        )
    record = {"pid": started.pid, "create_time": psutil.Process(started.pid).create_time()}
    service.record.write_text(json.dumps(record), encoding="utf-8")
    return started


def _wait_ready(service: Service, started: "subprocess.Popen[bytes]") -> bool:
    deadline = time.monotonic() + READY_SECONDS
    while started.poll() is None and time.monotonic() < deadline:
        if _answers(service.url + service.ready_path):
            return True
        time.sleep(POLL_SECONDS)
    return False


def _stop_tree(process: psutil.Process) -> None:
    with contextlib.suppress(psutil.NoSuchProcess):
        processes = [*process.children(recursive=True), process]
        for one in processes:
            with contextlib.suppress(psutil.NoSuchProcess):
                one.terminate()
        _, alive = psutil.wait_procs(processes, timeout=STOP_SECONDS)
        for one in alive:
            one.kill()


def start(service: Service) -> int:
    if _running(service):
        print(f"{service.name}: already running at {service.url}")
        return 0
    if _port_taken(service.url):
        print(f"{service.name}: port {urlsplit(service.url).port} is taken by another program")
        return 1
    started = _launch(service)
    if _wait_ready(service, started):
        print(f"{service.name}: running at {service.url}, log in {service.log.relative_to(ROOT)}")
        return 0
    stop(service)
    print(f"{service.name}: did not start, the end of {service.log.relative_to(ROOT)}:")
    print("\n".join(service.log.read_text(encoding="utf-8", errors="replace").splitlines()[-LOG_LINES:]))
    return 1


def stop(service: Service) -> int:
    process = _running(service)
    if process:
        _stop_tree(process)
    service.record.unlink(missing_ok=True)
    print(f"{service.name}: {'stopped' if process else 'not running'}")
    return 0


def status(service: Service) -> int:
    print(f"{service.name}: {f'running at {service.url}' if _running(service) else 'stopped'}")
    return 0


ACTIONS = {"start": start, "stop": stop, "status": status}


def main(argv: Sequence[str]) -> int:
    services = load_services()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=ACTIONS)
    parser.add_argument("service", nargs="?", choices=[service.name for service in services])
    args = parser.parse_args(argv)
    chosen = [service for service in services if args.service in {None, service.name}]
    return max([ACTIONS[args.action](service) for service in chosen])


if __name__ == "__main__":
    # A log may hold characters that the terminal cannot show.
    sys.stdout.reconfigure(errors="replace")  # type: ignore[union-attr]
    sys.exit(main(sys.argv[1:]))
