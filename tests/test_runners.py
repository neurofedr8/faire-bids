"""The `runners` kind: the deployment files of one host, run through `faire runners`."""

import pytest
import tomllib
import yaml
from click.testing import CliRunner
from faire import cli
from faire.cli import main
from faire.platform.fake import FakePlatform

from conftest import ROOT, VERSION

ROLES = ["sensitive-runner", "preproc-runner", "cache-runner", "faire-runner", "git-only-runner"]
# role: protected, runs Apptainer, volumes of the docker executor
EXPECTED = {
    "sensitive-runner": (True, True, ["/o:/o", "/s:/s", "/c:/c:ro"]),
    "preproc-runner": (True, True, ["/o:/o", "/c:/c:ro"]),
    "cache-runner": (True, False, ["/c:/c"]),
    "faire-runner": (True, False, ["/o:/o", "/s:/s", "/c:/c:ro"]),
    "git-only-runner": (False, True, []),
}


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "key")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "secret")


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
    assert runners == {role: {"description": f"{role}@h1", "tags": [role],
                              "protected": protected, "run_untagged": role == "git-only-runner"}}
    yaml.safe_load((tmp_path / "host" / "compose.yml").read_text())
    [entry] = tomllib.loads((tmp_path / "host" / "config.toml").read_text())["runners"]
    assert entry["name"] == f"{role}@h1" and entry["token"] == "glrt-1-1"
    assert entry["docker"]["privileged"] is False
    assert entry["docker"].get("devices") == (["/dev/fuse"] if apptainer else None)
    assert entry["docker"].get("security_opt") == (
        ["apparmor:unconfined", "seccomp:unconfined"] if apptainer else None)
    assert entry["docker"]["volumes"] == volumes
    assert entry.get("limit") == (1 if role == "cache-runner" else None)
    cache = [e for e in entry["environment"] if e.startswith("FAIRE_COLLECTION_CACHE")]
    assert bool(cache) == (role != "git-only-runner")
    [(spec, _)] = platform.runners.values()
    assert spec.protected is protected and spec.tags == (role,)


def test_all_roles_and_secrets(tmp_path, platform):
    result = run(tmp_path / "host", ROLES, "--data", "s3_secrets=true")
    assert result.exit_code == 0, result.output
    config = tomllib.loads((tmp_path / "host" / "config.toml").read_text())["runners"]
    assert [e["name"] for e in config] == [f"{r}@h1" for r in ROLES]
    with_keys = {e["name"].split("@")[0] for e in config
                 if "AWS_ACCESS_KEY_ID=key" in e["environment"]}
    assert with_keys == {"sensitive-runner", "faire-runner"}
    assert len({e["token"] for e in config}) == 5
