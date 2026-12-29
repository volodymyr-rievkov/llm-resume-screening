import json
import subprocess
import time
from unittest.mock import MagicMock

import psutil
import pytest

from scripts import services

PID = 4321
CREATED = 1700000000.25


@pytest.fixture(autouse=True)
def root(tmp_path, mocker, monkeypatch):
    """An empty project folder for the services script, without addresses from the shell."""
    for name in ("BACKEND_URL", "FRONTEND_PORT"):
        monkeypatch.delenv(name, raising=False)
    mocker.patch.object(services, "ROOT", tmp_path)
    return tmp_path


@pytest.fixture
def write_record(root):
    def write(name="backend", create_time=CREATED):
        path = root / "data" / "run" / f"{name}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"pid": PID, "create_time": create_time}), encoding="utf-8")
        return path

    return write


@pytest.fixture
def process(mocker):
    """The process behind the record, with one child."""
    found = MagicMock(spec=psutil.Process, pid=PID)
    found.create_time.return_value = CREATED
    found.children.return_value = [MagicMock(spec=psutil.Process)]
    mocker.patch.object(psutil, "Process", return_value=found)
    mocker.patch.object(psutil, "wait_procs", return_value=([], []))
    return found


@pytest.fixture
def popen(mocker, process):
    """Starts on free ports and is ready at once."""
    mocker.patch.object(services, "_port_taken", return_value=False)
    mocker.patch.object(services, "_answers", return_value=True)
    mocker.patch.object(time, "sleep")
    started = mocker.patch.object(subprocess, "Popen")
    started.return_value.pid = process.pid
    started.return_value.poll.return_value = None
    return started


@pytest.fixture
def failing_popen(mocker, popen):
    """Writes 30 lines to the log and never answers."""
    mocker.patch.object(services, "_answers", return_value=False)
    mocker.patch.object(time, "monotonic", side_effect=[0, 1, services.READY_SECONDS + 1])

    def launch(*_args, stdout, **_kwargs):
        stdout.write("".join(f"line {number}\n" for number in range(1, 31)).encode())
        return popen.return_value

    popen.side_effect = launch
    return popen
