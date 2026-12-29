import json
import shutil
import socket
from pathlib import Path

import psutil
import pytest
from dotenv import dotenv_values

from scripts import services

REPOSITORY = Path(__file__).parents[3]


def backend_record() -> Path:
    return services.load_services()[0].record


def test_start_runs_the_backend_on_its_address_and_writes_the_record(root, popen, process, capsys):
    assert services.main(["start", "backend"]) == 0

    command = popen.call_args.args[0]
    app = "llm_resume_screening.api.app:create_app"
    assert command[1:] == ["-m", "uvicorn", app, "--factory", "--host", "127.0.0.1", "--port", "8000"]
    assert popen.call_args.kwargs["cwd"] == root
    assert json.loads(backend_record().read_text(encoding="utf-8")) == {
        "pid": process.pid,
        "create_time": process.create_time.return_value,
    }
    assert "http://127.0.0.1:8000" in capsys.readouterr().out


def test_start_runs_the_dev_server_of_the_frontend(root, popen, mocker, capsys):
    mocker.patch.object(shutil, "which", return_value="npm.cmd")

    assert services.main(["start", "frontend"]) == 0

    assert popen.call_args.args[0] == ["npm.cmd", "run", "dev"]
    assert popen.call_args.kwargs["cwd"] == root / "frontend"
    assert "http://127.0.0.1:5173" in capsys.readouterr().out


def test_start_leaves_a_running_service_alone(write_record, popen, capsys):
    write_record()

    assert services.main(["start", "backend"]) == 0

    popen.assert_not_called()
    assert "already running" in capsys.readouterr().out


def test_start_refuses_a_port_taken_by_another_program(popen, mocker, capsys):
    mocker.patch.object(services, "_port_taken", return_value=True)

    assert services.main(["start", "backend"]) == 1

    popen.assert_not_called()
    assert not backend_record().exists()
    assert "port 8000 is taken by another program" in capsys.readouterr().out


@pytest.mark.parametrize("exit_code", [None, 1], ids=["no answer in time", "ended early"])
def test_start_that_fails_stops_the_process_and_prints_the_end_of_the_log(exit_code, failing_popen, process, capsys):
    failing_popen.return_value.poll.return_value = exit_code

    assert services.main(["start", "backend"]) == 1

    process.terminate.assert_called_once_with()
    assert not backend_record().exists()
    printed = capsys.readouterr().out.splitlines()
    assert "line 11" in printed
    assert "line 30" in printed
    assert "line 10" not in printed


def test_stop_ends_the_process_and_its_children(write_record, process, capsys):
    path = write_record()

    assert services.main(["stop", "backend"]) == 0

    child = process.children.return_value[0]
    process.children.assert_called_once_with(recursive=True)
    child.terminate.assert_called_once_with()
    process.terminate.assert_called_once_with()
    process.kill.assert_not_called()
    assert not path.exists()
    assert "backend: stopped" in capsys.readouterr().out


def test_stop_kills_what_does_not_end_in_time(write_record, process, mocker):
    write_record()
    mocker.patch.object(psutil, "wait_procs", return_value=([], [process]))

    services.main(["stop", "backend"])

    process.kill.assert_called_once_with()


def test_stop_accepts_a_child_that_has_just_ended(write_record, process):
    path = write_record()
    process.children.return_value[0].terminate.side_effect = psutil.NoSuchProcess(pid=1)

    assert services.main(["stop", "backend"]) == 0

    process.terminate.assert_called_once_with()
    assert not path.exists()


def test_stop_never_touches_a_process_that_reuses_the_pid(write_record, process, capsys):
    path = write_record(create_time=process.create_time.return_value - 100)

    assert services.main(["stop", "backend"]) == 0

    process.terminate.assert_not_called()
    assert not path.exists()
    assert "backend: not running" in capsys.readouterr().out


def test_stop_of_a_process_that_is_gone(write_record, mocker, capsys):
    path = write_record()
    mocker.patch.object(psutil, "Process", side_effect=psutil.NoSuchProcess(pid=1))

    assert services.main(["stop", "backend"]) == 0

    assert not path.exists()
    assert "backend: not running" in capsys.readouterr().out


def test_stop_without_a_record(process, capsys):
    assert services.main(["stop", "backend"]) == 0

    process.terminate.assert_not_called()
    assert "backend: not running" in capsys.readouterr().out


def test_status_of_both_without_a_name(write_record, process, capsys):
    write_record("frontend")

    assert services.main(["status"]) == 0

    assert capsys.readouterr().out.splitlines() == ["backend: stopped", "frontend: running at http://127.0.0.1:5173"]


def test_start_without_a_name_starts_both_and_reports_a_failure(popen, mocker):
    mocker.patch.object(services, "_port_taken", side_effect=[True, False])

    assert services.main(["start"]) == 1

    assert popen.call_count == 1


@pytest.mark.parametrize("argv", [["start", "database"], ["restart"], []])
def test_unknown_arguments_are_refused(argv, popen):
    with pytest.raises(SystemExit) as error:
        services.main(argv)

    assert error.value.code == 2
    popen.assert_not_called()


def addresses() -> list[str]:
    return [service.url for service in services.load_services()]


def test_default_addresses_are_those_of_the_env_example():
    example = dotenv_values(REPOSITORY / ".env.example")

    assert addresses() == [example["BACKEND_URL"], f"http://127.0.0.1:{example['FRONTEND_PORT']}"]


def test_addresses_come_from_the_env_file_and_the_shell_wins(root, monkeypatch):
    (root / ".env").write_text("BACKEND_URL=http://127.0.0.1:9000\nFRONTEND_PORT=9001\n", encoding="utf-8")
    monkeypatch.setenv("FRONTEND_PORT", "9002")

    assert addresses() == ["http://127.0.0.1:9000", "http://127.0.0.1:9002"]


def test_empty_values_mean_the_defaults(root):
    (root / ".env").write_text("BACKEND_URL=\nFRONTEND_PORT=\n", encoding="utf-8")

    assert addresses() == ["http://127.0.0.1:8000", "http://127.0.0.1:5173"]


@pytest.mark.parametrize(("code", "expected"), [(0, True), (10061, False)])
def test_a_port_is_taken_when_something_accepts_connections(code, expected, mocker):
    connection = mocker.patch.object(socket, "socket").return_value.__enter__.return_value
    connection.connect_ex.return_value = code

    assert services._port_taken("http://127.0.0.1:8000") is expected

    connection.connect_ex.assert_called_once_with(("127.0.0.1", 8000))


@pytest.mark.parametrize(("effect", "expected"), [(None, True), (OSError(), False)])
def test_a_service_is_ready_when_it_answers(effect, expected, mocker):
    mocker.patch.object(services, "urlopen", side_effect=effect)

    assert services._answers("http://127.0.0.1:8000/api/config") is expected
