"""The `runners` kind: the deployment files of one host, run through `faire runners`."""

import os
import subprocess
import tomllib
from itertools import pairwise

import pytest
import yaml
from click.testing import CliRunner
from faire import cli
from faire.cli import main
from faire.platform.fake import FakePlatform

from conftest import ROOT, VERSION

# FAIRE_ENABLE_REMOTES of each role: git only for the first, the stores it mounts for the rest
REMOTES = {
    "sensitive-runner": "collection-* accepted-*",
    "preproc-runner": "collection-site-* accepted-site-*",
    "cache-runner": "",
    "faire-runner": "collection-* accepted-*",
    "git-only-runner": "",
}
ROLES = ["sensitive-runner", "preproc-runner", "cache-runner", "faire-runner", "git-only-runner"]
HOST_ONLY = ("git-only-runner", "faire-runner", "cache-runner")
# role: protected, runs Apptainer, volumes of the docker executor
EXPECTED = {
    "sensitive-runner": (True, True, ["/o:/o", "/s:/s", "/c:/c:ro"]),
    "preproc-runner": (True, True, ["/o:/o", "/c:/c:ro"]),
    "cache-runner": (True, False, ["/c:/c"]),
    "faire-runner": (True, False, ["/o:/o", "/s:/s", "/c:/c:ro"]),
    "git-only-runner": (False, True, []),
}


@pytest.fixture
def platform(tmp_path, monkeypatch):
    fake = FakePlatform(tmp_path / "platform")
    monkeypatch.setattr(cli, "_platform", lambda *args: fake)
    return fake


def run(directory, roles, *args):
    return CliRunner().invoke(main, [
        "runners", str(ROOT), str(directory), "--vcs-ref", VERSION, "--defaults",
        "--platform", "gitlab", "--data", f"roles=[{', '.join(roles)}]", "--data", "host=h1",
        "--data", "open_store=/o", "--data", "sensitive_store=/s", "--data", "cache_store=/c",
        *args])


@pytest.mark.parametrize("role", ROLES)
def test_role(tmp_path, platform, role):
    result = run(tmp_path / "host", [role])
    assert result.exit_code == 0, result.output
    runners = yaml.safe_load((tmp_path / "host" / "runners.yml").read_text())
    protected, apptainer, volumes = EXPECTED[role]
    # the preprocessing rules run up to 48h (faire-timeout): that runner allows 72h
    limit = {"maximum_timeout": 259200} if role == "preproc-runner" else {}
    assert runners == {role: {"description": f"{role}@h1", "tags": [role],
                              "protected": protected, "run_untagged": role == "git-only-runner",
                              **limit}}
    yaml.safe_load((tmp_path / "host" / "compose.yml").read_text())
    [entry] = tomllib.loads((tmp_path / "host" / "config.toml").read_text())["runners"]
    assert entry["name"] == f"{role}@h1" and entry["token"] == "glrt-1-1"
    assert entry["docker"]["privileged"] is False
    assert entry["docker"].get("devices") == (["/dev/fuse"] if apptainer else None)
    assert entry["docker"].get("security_opt") == (
        ["apparmor:unconfined", "seccomp:unconfined"] if apptainer else None)
    assert entry["docker"]["volumes"] == volumes
    assert entry.get("limit") == (1 if role == "cache-runner" else None)
    assert f"FAIRE_ENABLE_REMOTES={REMOTES[role]}" in entry["environment"]
    cache = [e for e in entry["environment"] if e.startswith("FAIRE_COLLECTION_CACHE")]
    assert bool(cache) == (role != "git-only-runner")
    [(spec, _)] = platform.runners.values()
    assert spec.protected is protected and spec.tags == (role,)
    assert spec.maximum_timeout == limit.get("maximum_timeout")


def test_all_roles(tmp_path, platform):
    result = run(tmp_path / "host", ROLES)
    assert result.exit_code == 0, result.output
    config = tomllib.loads((tmp_path / "host" / "config.toml").read_text())["runners"]
    assert [e["name"] for e in config] == [f"{r}@h1" for r in ROLES]
    assert not [e for e in config if any(v.startswith("AWS_") for v in e["environment"])]
    assert len({e["token"] for e in config}) == 5


@pytest.mark.parametrize("slurm", [False, True])
def test_apptainer_config(tmp_path, platform, slurm):
    result = run(tmp_path / "host", ROLES, "--data", f"apptainer_slurm={str(slurm).lower()}")
    assert result.exit_code == 0, result.output
    text = (tmp_path / "host" / "config.apptainer.toml").read_text()
    assert "@TOKEN" not in text
    config = tomllib.loads(text)["runners"]
    docker = tomllib.loads((tmp_path / "host" / "config.toml").read_text())["runners"]
    assert [e["name"] for e in config] == [e["name"] for e in docker]
    assert [e["token"] for e in config] == [e["token"] for e in docker]
    for entry in config:
        role = entry["name"].split("@")[0]
        # the light runners stay on the host whatever `apptainer_slurm` says
        mode = "useslurm" if slurm and role not in HOST_ONLY else "noslurm"
        assert entry["executor"] == "custom"
        assert entry["custom"]["run_args"] == ["apptainer", mode]
        assert entry["custom"]["run_exec"].endswith("/src/run.sh")
    by_role = {e["name"].split("@")[0]: e for e in config}
    assert "APPTAINER_EXEC_OPTIONS=--bind /o,/s,/c:/c:ro" in by_role["faire-runner"]["environment"]
    assert "APPTAINER_EXEC_OPTIONS=--bind /c" in by_role["cache-runner"]["environment"]
    assert by_role["cache-runner"]["limit"] == 1
    # nothing to bind: no variable, as a bare `--bind` would take the image as its argument
    assert not [v for v in by_role["git-only-runner"]["environment"]
                if v.startswith("APPTAINER_EXEC_OPTIONS")]
    for e in config:
        assert any(v.startswith("FAIRE_ENABLE_REMOTES=") for v in e["environment"])


@pytest.mark.parametrize("roles, stores", [
    (ROLES, ["/o", "/s", "/c"]),
    (["preproc-runner"], ["/o", "/c:/c:ro"]),
    (["git-only-runner"], []),
])
def test_start_script_binds(tmp_path, platform, roles, stores):
    workdir = tmp_path / "work"
    result = run(tmp_path / "host", roles, "--data", f"apptainer_workdir={workdir}")
    assert result.exit_code == 0, result.output
    # stand-ins for the host: SLURM's directories, and an apptainer that prints its arguments
    fake = tmp_path / "bin"
    fake.mkdir()
    (fake / "apptainer").write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
    (fake / "apptainer").chmod(0o755)
    env = {"PATH": f"{fake}:{os.environ['PATH']}", "SLURM_BIN_DIR": str(fake),
           "SLURM_LIB_DIR": str(fake), "SLURM_CONF_DIR": str(fake)}
    script = tmp_path / "host" / "start_runner_slurm_apptainer.sh"
    args = subprocess.run(["bash", str(script)], env=env, check=True, capture_output=True,
                          text=True).stdout.splitlines()
    binds = [b for a, b in pairwise(args) if a == "-B"]
    assert f"{workdir}:{workdir}" in binds and (workdir / "workspace").is_dir()
    # "/o" binds /o at /o; "/c:/c:ro" is already in that form
    assert [b for b in binds if b.startswith(("/o", "/s", "/c"))] == [
        s if ":" in s else f"{s}:{s}" for s in stores]


def test_start_script_follows_symlinks(tmp_path, platform):
    real = tmp_path / "real"
    for name in ("work", "conf", "elsewhere", "bin", "sbin", "lib"):
        (real / name).mkdir(parents=True)
    # a symlinked parent of the workdir, a config file linked out of its directory through
    # a second link, and a binary that PATH finds through a link
    (tmp_path / "link").symlink_to(real)
    (real / "elsewhere" / "slurm.conf").write_text("")
    (real / "elsewhere" / "middle").symlink_to("slurm.conf")
    (real / "conf" / "slurm.conf").symlink_to("../elsewhere/middle")
    for path, text in ((real / "sbin" / "sbatch", ""),
                       (real / "bin" / "apptainer", 'printf "%s\\n" "$@"; env')):
        path.write_text(f"#!/bin/sh\n{text}\n")
        path.chmod(0o755)
    (real / "bin" / "sbatch").symlink_to(real / "sbin" / "sbatch")
    workdir = tmp_path / "link" / "work"
    result = run(tmp_path / "host", ["git-only-runner"], "--data", f"apptainer_workdir={workdir}")
    assert result.exit_code == 0, result.output
    env = {"PATH": f"{real / 'bin'}:{os.environ['PATH']}", "SLURM_CONF_DIR": str(real / "conf"),
           "SLURM_LIB_DIR": str(real / "lib")}
    script = tmp_path / "host" / "start_runner_slurm_apptainer.sh"
    out = subprocess.run(["bash", str(script)], env=env, check=True, capture_output=True,
                         text=True).stdout.splitlines()
    binds = [b for a, b in pairwise(out) if a == "-B"]
    for path in (workdir, real / "work", real / "elsewhere" / "middle",
                 real / "elsewhere" / "slurm.conf", real / "sbin" / "sbatch",
                 real / "bin" / "sbatch"):
        assert f"{path}:{path}" in binds
    assert len(binds) == len(set(binds))
    assert f"APPTAINERENV_SLURM_CONF={real / 'conf' / 'slurm.conf'}" in out
