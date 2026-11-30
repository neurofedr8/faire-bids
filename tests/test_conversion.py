"""One session from the streams to raw BIDS with the real conversion images.

The study is initialised from the example ma-DMP (see `conftest.study_dmp`) on faire's fake
platform; the commands are those a study's CI runs: `faire index` per stream, `faire run --task
update` on the `base` branch of `rawbids`, then, on the session branch, the planned tasks wave
after wave (`faire plan`, `faire run --task`, `faire status`) and the collection checks
(`faire test`). The rules, images, heuristics and scripts are the production ones. Needs
Apptainer and network access to the conversion collections.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from fnmatch import fnmatch
from pathlib import Path

import pytest
from sampledata import TASK, TASK_WITHOUT_BOLD, has_dicoms, received

from conftest import study_dmp

pytestmark = [
    pytest.mark.skipif(shutil.which("apptainer") is None, reason="needs Apptainer"),
    pytest.mark.skipif(not has_dicoms(), reason="no sample DICOMs (see sampledata.DATA)"),
]

GROUP = "lab/study"
SUBJECT, SESSION = "01", "01"
SESSION_BRANCH = f"convert/subject-{SUBJECT}_session-{SESSION}"
# Streams under test; FAIRE_BIDS_TEST_STREAMS=dicoms (comma separated) narrows the run.
STREAMS = tuple(os.environ.get("FAIRE_BIDS_TEST_STREAMS", "dicoms,physio,ephys,beh").split(","))
RULES = {"dicoms": ("heudiconv", "deface"), "physio": ("phys2bids",),
         "ephys": ("mieeg2bids",), "beh": ("beh2bids",)}
S = "sub-01/ses-01"
# Files each rule must have written in the session (glob patterns).
OUTPUTS = {
    "heudiconv": [f"{S}/anat/sub-01_ses-01_*T1w.nii.gz",
                  f"{S}/func/sub-01_ses-01_task-{TASK}*_bold.nii.gz"],
    "phys2bids": [f"{S}/func/sub-01_ses-01_task-{TASK}*_physio.tsv.gz"],
    "mieeg2bids": [f"{S}/eeg/sub-01_ses-01_task-{TASK}*_eeg.*"],
    "beh2bids": [f"{S}/func/sub-01_ses-01_task-{TASK}*_events.tsv",
                 f"{S}/beh/sub-01_ses-01_task-{TASK_WITHOUT_BOLD}_beh.tsv"],
    "deface": [f"{S}/anat/sub-01_ses-01_*T1w.nii.gz"],
}
# Rules reading what heudiconv wrote (`faire-after = heudiconv`).
AFTER_HEUDICONV = tuple(r for r in ("phys2bids", "beh2bids", "deface")
                        if any(r in RULES[s] for s in STREAMS))
OUTPUTS = {r: p for r, p in OUTPUTS.items() if any(r in RULES[s] for s in STREAMS)}
MAX_WAVES = 5


def faire(cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    result = subprocess.run(["faire", *args], cwd=cwd, capture_output=True, text=True)
    if check:
        assert result.returncode == 0, (
            f"`faire {' '.join(args)}` failed in {cwd}:\n{result.stdout}{result.stderr}")
    return result


def checkout(platform, path: str, branch: str, dest: Path) -> Path:
    """A fresh clone of the platform repository ``path`` on ``branch``, as a CI job has."""
    from datalad.api import clone

    repo = platform.get_repository(f"{GROUP}/{path}")
    ds = clone(source=repo.url, path=str(dest), result_renderer="disabled")
    ds.repo.call_git(["checkout", "-q", "-B", branch, f"refs/remotes/origin/{branch}"])
    return dest


def git(path: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=path, check=True, capture_output=True,
                          text=True).stdout


@pytest.fixture(scope="module")
def study(tmp_path_factory):
    """Root directory of the test study, and its fake platform."""
    from faire.platform.fake import FakePlatform

    root = tmp_path_factory.mktemp("study")
    return root, FakePlatform(root / "platform", group=GROUP)


@pytest.fixture(scope="module")
def session(study) -> Path:
    """The study initialised, one session indexed into each stream, and the session branch of
    `rawbids` opened by the update task: a clone of that branch."""
    from faire.plan import Plan
    from faire.project import Project

    root, platform = study
    doc = study_dmp(root, STREAMS)
    dmp = root / "dmp.json"
    dmp.write_text(json.dumps(doc, indent=1))
    faire(root, "validate", str(dmp))
    project = Project(Plan.from_document(doc), dmp, root / "work", platform)
    report = project.init()
    assert report.differences == [], report.differences

    for stream in STREAMS:
        instance = project.plan.datasets[stream].instruments[0].instance
        directory = received(root / "received", stream, SUBJECT, SESSION)
        faire(root, "index", str(project.path(f"sourcedata/{stream}/{instance}")),
              str(directory))

    base = checkout(platform, "rawbids", "base", root / "ci-base")
    faire(base, "run", "--task", "update")
    sessions = git(base, "ls-remote", "--heads", "origin", "convert/*").split()[1::2]
    assert sessions == [f"refs/heads/{SESSION_BRANCH}"], sessions
    return checkout(platform, "rawbids", SESSION_BRANCH, root / "ci-session")


def run_waves(work: Path) -> list[str]:
    """Run the planned tasks wave after wave, each after the tasks it needs; the rules run."""
    ran: list[str] = []
    for _ in range(MAX_WAVES):
        tasks = json.loads(faire(work, "plan").stdout)
        if not tasks:
            return ran
        ids, done = {t["id"] for t in tasks}, set()
        pending = list(tasks)
        while pending:
            ready = [t for t in pending if not (set(t["after"]) & ids) - done]
            assert ready, f"tasks waiting on each other: {[t['id'] for t in pending]}"
            for task in ready:
                result = faire(work, "run", "--task", task["id"], check=False)
                assert result.returncode == 0, (
                    f"rule {task['rule']} failed on {task['sample']}:\n"
                    f"{result.stdout}{result.stderr}")
                ran.append(task["rule"])
                done.add(task["id"])
                pending.remove(task)
        faire(work, "status")
    raise AssertionError(f"still tasks to run after {MAX_WAVES} waves; ran {ran}")


def test_session_converted(study, session):
    ran = run_waves(session)
    for rule in AFTER_HEUDICONV:
        assert ran.index(rule) > ran.index("heudiconv"), f"{rule} ran before heudiconv: {ran}"
    assert sorted(ran) == sorted(OUTPUTS), ran

    files = git(session, "ls-tree", "-r", "--name-only", "HEAD").split()
    for rule, patterns in OUTPUTS.items():
        for pattern in patterns:
            assert any(fnmatch(f, pattern) for f in files), f"{rule} wrote no {pattern}"

    # the checks run in a fresh clone of the pushed branch, as a CI job has (files ignored by
    # git, such as tool byproducts, are not there)
    root, platform = study
    fresh = checkout(platform, "rawbids", SESSION_BRANCH, root / "ci-checks")
    checks = faire(fresh, "test", "--stage", "collection", check=False)
    assert checks.returncode == 0, f"collection checks failed:\n{checks.stdout}{checks.stderr}"
