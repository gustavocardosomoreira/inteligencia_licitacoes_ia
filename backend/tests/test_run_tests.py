from unittest.mock import Mock, patch

from scripts.run_tests import build_pytest_command, main


def test_build_pytest_command_adds_parallel_defaults_without_mutating_arguments():
    arguments = ["tests/", "-q"]

    command = build_pytest_command(arguments, xdist_available=True)

    assert arguments == ["tests/", "-q"]
    assert command[-3:] == ["-n", "4", "--dist=worksteal"]


def test_build_pytest_command_preserves_explicit_xdist_options():
    command = build_pytest_command(
        ["tests/", "-n", "2", "--dist=loadscope"],
        xdist_available=True,
    )

    assert command == [
        command[0],
        "-m",
        "pytest",
        "tests/",
        "-n",
        "2",
        "--dist=loadscope",
    ]


def test_main_reports_serial_fallback_and_preserves_exit_code(capsys):
    completed = Mock(returncode=7)

    with (
        patch("scripts.run_tests.importlib.util.find_spec", return_value=None),
        patch("scripts.run_tests.subprocess.run", return_value=completed) as run,
    ):
        result = main(["tests/", "-q"])

    assert result == 7
    assert "falling back to serial" in capsys.readouterr().err
    run.assert_called_once()
    assert run.call_args.kwargs == {"check": False}
    assert run.call_args.args[0][-2:] == ["tests/", "-q"]
