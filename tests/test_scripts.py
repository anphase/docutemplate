"""The check scripts in a checkout with no `.venv`: uv, when installed, supplies the environment."""

import os
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).parents[1] / "scripts"

pytestmark = pytest.mark.skipif(os.name != "posix", reason="the check scripts need a POSIX shell")


def _logger(path, name, log, then=""):
    """A command that logs its name and each argument in brackets, then runs `then`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    body = f"{{ printf '%s' '{name}'; printf ' [%s]' \"$@\"; echo; }} >> {shlex.quote(str(log))}"
    path.write_text(f"#!/bin/sh\n{body}\n{then}\n", encoding="utf-8")
    path.chmod(0o755)


@pytest.fixture
def checkout(tmp_path):
    """A checkout whose tools only log how they were called; its PATH has no python."""
    shutil.copytree(SCRIPTS, tmp_path / "scripts")
    log = tmp_path / "log"
    log.touch()
    (tmp_path / "uv.lock").touch()
    env_bin = tmp_path / "uv-env" / "bin"
    _logger(env_bin / "python", "uv-env", log)
    # Like `uv run <options> scripts/...`: activate the environment, then run the script.
    _logger(
        tmp_path / "bin" / "uv",
        "uv",
        log,
        f"export VIRTUAL_ENV={shlex.quote(str(env_bin.parent))}\n"
        f'export PATH={shlex.quote(str(env_bin))}:"$PATH"\n'
        'while [ "${1#scripts/}" = "$1" ]; do shift; done\n'
        'exec "$@"',
    )
    (tmp_path / "bin" / "dirname").symlink_to(shutil.which("dirname"))

    def run(script, *args, **env):
        result = subprocess.run(
            ["/bin/sh", tmp_path / "scripts" / script, *args],
            env={"PATH": str(tmp_path / "bin"), **env},
            capture_output=True,
            text=True,
            timeout=30,  # a script that keeps calling uv would never end
        )
        return result, log.read_text(encoding="utf-8").splitlines()

    return run


@pytest.mark.parametrize("script", ["check.sh", "ci-local.sh"])
def test_without_a_venv_the_scripts_run_once_in_the_locked_uv_environment(checkout, script):
    result, calls = checkout(script, "-k", "two words")
    assert result.returncode == 0, result.stderr
    options = "[--isolated] [--locked] [--extra] [dev] [--extra] [images]"
    assert calls[0] == f"uv [run] {options} [scripts/{script}] [-k] [two words]"
    assert [call for call in calls if call.startswith("uv ")] == calls[:1]
    assert "uv-env [-m] [mypy]" in calls
    pytest_call = next(call for call in calls if call.startswith("uv-env [-m] [pytest]"))
    assert pytest_call.endswith(" [-k] [two words]")


@pytest.mark.parametrize("script", ["check.sh", "ci-local.sh"])
def test_a_venv_or_an_active_environment_is_used_before_uv(checkout, tmp_path, script):
    active = tmp_path / "active"
    _logger(active / "bin" / "python", "active", tmp_path / "log")
    path = os.pathsep.join([str(active / "bin"), str(tmp_path / "bin")])
    result, calls = checkout(script, VIRTUAL_ENV=str(active), PATH=path)
    assert result.returncode == 0, result.stderr
    assert calls and all(call.startswith("active ") for call in calls)

    (tmp_path / "log").write_text("", encoding="utf-8")
    _logger(tmp_path / ".venv" / "bin" / "python", "venv", tmp_path / "log")
    result, calls = checkout(script)
    assert result.returncode == 0, result.stderr
    assert calls and all(call.startswith("venv ") for call in calls)


@pytest.mark.parametrize("script", ["check.sh", "ci-local.sh"])
def test_without_a_lockfile_the_scripts_use_the_system_python(checkout, tmp_path, script):
    (tmp_path / "uv.lock").unlink()
    _logger(tmp_path / "bin" / "python", "system", tmp_path / "log")
    result, calls = checkout(script)
    assert result.returncode == 0, result.stderr
    assert calls and all(call.startswith("system ") for call in calls)
