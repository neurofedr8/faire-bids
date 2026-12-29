"""One session from the streams to raw BIDS with the real conversion images.

The study is initialised from the example ma-DMP (see `conftest.study_dmp`) on faire's fake
platform; the commands are those a study's CI runs: `faire index` per stream, `faire run --task
update` on the `base` branch of `rawbids`, then, on the session branch, the planned tasks wave
after wave (`faire plan`, `faire run --task`, `faire status`) and the collection checks
(`faire test`). The rules, images, heuristics and scripts are the production ones. Needs
Apptainer and network access to the conversion collections.
"""

from __future__ import annotations

import csv
import json
import os
import shutil
import subprocess
from fnmatch import fnmatch
from pathlib import Path

import pytest

from conftest import study_dmp
from sampledata import TASK, TASK_WITHOUT_BOLD, has_dicoms, received

pytestmark = [
    pytest.mark.skipif(shutil.which("apptainer") is None, reason="needs Apptainer"),
    pytest.mark.skipif(not has_dicoms(), reason="no sample DICOMs (see sampledata.DATA)"),
]

GROUP = "lab/study"
SUBJECT = "01"
# Session of each stream: an ephys session is separate from the MRI session (unless EEG is
# recorded in the scanner), so its stream is received as its own session.
# FAIRE_BIDS_TEST_EPHYS_SESSION=01 puts it in the MRI session, as for simultaneous EEG-fMRI.
STREAM_SESSION = {"dicoms": "01", "physio": "01", "beh": "01",
                  "ephys": os.environ.get("FAIRE_BIDS_TEST_EPHYS_SESSION", "eeg1")}
# Streams under test; FAIRE_BIDS_TEST_STREAMS=dicoms (comma separated) narrows the run.
STREAMS = tuple(os.environ.get("FAIRE_BIDS_TEST_STREAMS", "dicoms,physio,ephys,beh").split(","))
SESSIONS = sorted({STREAM_SESSION[s] for s in STREAMS})
RULES = {"dicoms": ("heudiconv", "deface", "anonymize"), "physio": ("phys2bids",),
         "ephys": ("mieeg2bids", "anonymize"), "beh": ("beh2bids",)}


def branch(session: str) -> str:
    return f"convert/subject-{SUBJECT}_session-{session}"


# Files each rule must have written in its session (glob patterns; SES is the session).
S = "sub-01/ses-SES"
OUTPUTS = {
    "heudiconv": [f"{S}/anat/sub-01_ses-SES_*T1w.nii.gz",
                  f"{S}/func/sub-01_ses-SES_task-{TASK}*_bold.nii.gz"],
    "phys2bids": [f"{S}/func/sub-01_ses-SES_task-{TASK}*_physio.tsv.gz"],
    "mieeg2bids": [f"{S}/eeg/sub-01_ses-SES_task-{TASK}*_eeg.*"],
    "beh2bids": [f"{S}/func/sub-01_ses-SES_task-{TASK}*_events.tsv",
                 f"{S}/beh/sub-01_ses-SES_task-{TASK_WITHOUT_BOLD}_beh.tsv"],
    "deface": [f"{S}/anat/sub-01_ses-SES_*T1w.nii.gz"],
    "anonymize": [f"{S}/sub-01_ses-SES_scans.tsv"],
}


def session_rules(session: str) -> dict[str, list[str]]:
    """The rules of the streams received as ``session``, with their expected outputs."""
    return {r: [p.replace("SES", session) for p in OUTPUTS[r]]
            for s in STREAMS if STREAM_SESSION[s] == session for r in RULES[s]}


# Rules planned for every session of their stream but with nothing to do on the sample: the
# gradient unwarping reads the `rec-ND` images, which the phantom (scanner-corrected) has not.
NO_INPUTS = ("gradunwarp",)
MAX_WAVES = 5
# A study keeps this in a masked CI/CD variable (`mieeg2bids --anonymize $MIEEG2BIDS_DAYSBACK`);
# the rule fails without it. Large enough to give dates before 1925.
DAYSBACK = "33000"


def faire(cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    env = {**os.environ, "MIEEG2BIDS_DAYSBACK": DAYSBACK}
    result = subprocess.run(["faire", *args], cwd=cwd, capture_output=True, text=True, env=env)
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
    """Root directory of the test study, and its fake platform. The platform's repositories
    (`origin` of every clone) and the RIA stores are local paths: bound into the containers, whose
    `/tmp` is their own, so that a rule fetching from them (`anonymize`) reaches them as it
    reaches URLs in CI."""
    from faire.platform.fake import FakePlatform

    root = tmp_path_factory.mktemp("study")
    platform = FakePlatform(root / "platform", group=GROUP)
    with pytest.MonkeyPatch.context() as patch:
        shared = [root / name for name in ("platform", "ria", "sensitive-ria")]
        for path in shared:  # a bind needs its source to exist
            path.mkdir(exist_ok=True)
        patch.setenv("APPTAINER_BIND", ",".join(map(str, shared)))
        # an identity for the commits git-annex makes in the containers (a CI job has one)
        for who in ("AUTHOR", "COMMITTER"):
            patch.setenv(f"APPTAINERENV_GIT_{who}_NAME", "faire-bids tests")
            patch.setenv(f"APPTAINERENV_GIT_{who}_EMAIL", "tests@example.org")
        yield root, platform


@pytest.fixture(scope="module")
def sessions(study) -> dict[str, Path]:
    """The study initialised, one session indexed into each stream, and the session branches
    of `rawbids` opened by the update task: a clone of each branch."""
    from faire.plan import Plan
    from faire.project import Project

    root, platform = study
    doc = study_dmp(root, STREAMS, [[s for s in STREAMS if STREAM_SESSION[s] == name]
                                    for name in SESSIONS])
    dmp = root / "dmp.json"
    dmp.write_text(json.dumps(doc, indent=1))
    faire(root, "validate", str(dmp))
    project = Project(Plan.from_document(doc), dmp, root / "work", platform)
    report = project.init()
    assert report.differences == [], report.differences

    for stream in STREAMS:
        instance = project.plan.datasets[stream].instruments[0].instance
        directory = received(root / "received", stream, SUBJECT, STREAM_SESSION[stream])
        faire(root, "index", str(project.path(f"sourcedata/{stream}/{instance}")),
              str(directory))

    base = checkout(platform, "rawbids", "base", root / "ci-base")
    faire(base, "run", "--task", "update")
    heads = git(base, "ls-remote", "--heads", "origin", "convert/*").split()[1::2]
    assert sorted(heads) == [f"refs/heads/{branch(s)}" for s in SESSIONS], heads
    return {s: checkout(platform, "rawbids", branch(s), root / f"ci-session-{s}")
            for s in SESSIONS}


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
                # errors of the command (Apptainer's FATAL, the tool's ERROR logs) first, ahead
                # of DataLad's traceback
                errors = [line for line in result.stderr.splitlines()
                          if line.lstrip().startswith(("FATAL", "ERROR", "CRITICAL"))]
                assert result.returncode == 0, (
                    f"rule {task['rule']} failed on {task['sample']}:\n"
                    + "".join(f"  {line}\n" for line in errors)
                    + f"full output:\n{result.stdout}{result.stderr}")
                if task["rule"] in NO_INPUTS and result.stdout.strip().endswith(": no-inputs"):
                    done.add(task["id"])
                    pending.remove(task)
                    continue
                # a planned task must run (not end as no-inputs or up-to-date)
                assert result.stdout.strip().endswith(": ran"), (
                    f"rule {task['rule']} did not run on {task['sample']}: {result.stdout}")
                ran.append(task["rule"])
                done.add(task["id"])
                pending.remove(task)
        faire(work, "status")
    raise AssertionError(f"still tasks to run after {MAX_WAVES} waves; ran {ran}")


def annex_key(work: Path, revision: str, path: str) -> str:
    """The git-annex key of ``path`` at ``revision``: the target of its symlink, or the pointer
    of an unlocked file."""
    return git(work, "show", f"{revision}:{path}").strip().rsplit("/", 1)[-1]


def stored(store: Path, key: str) -> bool:
    """Whether a RIA store holds the annexed content ``key``."""
    return any(p.is_file() for p in store.rglob(key) if "objects" in p.parts)


def assert_undefaced_kept_out_of_open_store(root: Path, work: Path) -> None:
    """The first version of each anatomical image is the undefaced one (restricted-content): it
    must be in the sensitive store only, and the defaced one in the open store."""
    images = [f for f in git(work, "ls-tree", "-r", "--name-only", "HEAD").split()
              if fnmatch(f, "sub-*/ses-*/anat/*T1w.nii.gz")]
    assert images, "no anatomical image to check"
    for image in images:
        revisions = git(work, "log", "--format=%H", "--", image).split()
        assert len(revisions) >= 2, f"{image} was not rewritten by the defacing"
        undefaced, defaced = annex_key(work, revisions[-1], image), annex_key(work, "HEAD", image)
        assert undefaced != defaced, f"{image} is unchanged by the defacing"
        assert stored(root / "sensitive-ria", undefaced), f"undefaced {image} not kept"
        assert not stored(root / "ria", undefaced), f"undefaced {image} reached the open store"
        assert stored(root / "ria", defaced), f"defaced {image} not in the open store"


@pytest.mark.parametrize("name", SESSIONS)
def test_session_converted(study, sessions, name):
    work, rules = sessions[name], session_rules(name)
    ran = run_waves(work)
    for rule in ("phys2bids", "beh2bids", "deface", "anonymize"):  # `faire-after = heudiconv`
        if rule in rules and "heudiconv" in rules:
            assert ran.index(rule) > ran.index("heudiconv"), f"{rule} ran before heudiconv: {ran}"
    assert sorted(ran) == sorted(rules), ran

    files = git(work, "ls-tree", "-r", "--name-only", "HEAD").split()
    for rule, patterns in rules.items():
        for pattern in patterns:
            assert any(fnmatch(f, pattern) for f in files), f"{rule} wrote no {pattern}"

    if "heudiconv" in rules:  # the session's age, from the DICOM headers
        with (work / f"sub-{SUBJECT}" / f"sub-{SUBJECT}_sessions.tsv").open() as table:
            ages = {r["session_id"]: r["age"] for r in csv.DictReader(table, delimiter="\t")}
        assert ages.get(f"ses-{name}", "n/a") != "n/a", ages

    if {"heudiconv", "deface"} <= set(rules):
        assert_undefaced_kept_out_of_open_store(study[0], work)

    # the checks run in a fresh clone of the pushed branch, as a CI job has (files ignored by
    # git, such as tool byproducts, are not there)
    root, platform = study
    fresh = checkout(platform, "rawbids", branch(name), root / f"ci-checks-{name}")
    checks = faire(fresh, "test", "--stage", "collection", check=False)
    assert checks.returncode == 0, f"collection checks failed:\n{checks.stdout}{checks.stderr}"
