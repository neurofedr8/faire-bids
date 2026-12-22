"""faire's merge drivers in the rendered datasets: sessions are converted on separate branches
and write the same tables and sidecars."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from datalad.api import Dataset
from datalad.support.gitrepo import GitRepo
from faire.merging import drivers

from conftest import render

# the kinds whose sessions are merged; streams only have `dev`
KINDS = ("bids", "bids-study", "fmriprep", "smriprep", "mriqc", "qsiprep", "qsirecon", "aslprep",
         "nibabies")


@pytest.mark.parametrize("kind", KINDS)
def test_attributes(tmp_path, kind):
    repo = GitRepo(str(render(kind, tmp_path / kind)), create=True)

    def attr(name, path):
        return repo.call_git(["check-attr", name, "--", path]).split(": ")[-1].strip()

    for table in ("participants.tsv", "sub-01/sub-01_sessions.tsv"):
        assert attr("merge", table) == "faire-tsv"
        assert attr("annex.largefiles", table) == "nothing"
    assert attr("merge", "sessions.json") == "faire-json"
    assert attr("annex.largefiles", "sessions.json") == "nothing"
    assert attr("faire-conflict", "participants.tsv") == "keep"
    assert attr("faire-conflict", "sub-01/sub-01_sessions.tsv") == "unspecified"


def table(*rows: str) -> str:
    return "".join(r.replace(" ", "\t") + "\n" for r in rows)


def write(root: Path, session: str, age: str) -> None:
    """What converting one session of sub-01 leaves in the shared files."""
    files = {
        "participants.tsv": table("participant_id age sex", f"sub-01 {age} F"),
        "sub-01/sub-01_sessions.tsv": table("session_id age", f"ses-{session} {age}"),
        "sessions.json": json.dumps({f"stream{session}": {"Description": session}}, indent=2),
    }
    for name, text in files.items():
        (root / name).parent.mkdir(exist_ok=True)
        (root / name).write_text(text)


def test_two_sessions_of_a_subject(tmp_path):
    root = render("bids", tmp_path / "bids")
    repo = GitRepo(str(root), create=True)

    def commit(message):
        repo.call_git(["add", "-A"])
        repo.call_git(["commit", "-q", "-m", message])

    commit("template")
    start = repo.get_hexsha()
    for session, age in (("01", "25"), ("02", "26")):
        repo.call_git(["checkout", "-q", "-B", session, start])
        write(root, session, age)
        commit(session)
    repo.call_git(["checkout", "-q", "-B", "dev", start])
    with drivers(Dataset(root), keep="ours"):
        for session in ("01", "02"):
            repo.call_git(["merge", "-q", "--no-ff", "--no-edit", session])

    assert (root / "participants.tsv").read_text() == table("participant_id age sex",
                                                            "sub-01 25 F")
    assert (root / "sub-01" / "sub-01_sessions.tsv").read_text() == table(
        "session_id age", "ses-01 25", "ses-02 26")
    assert set(json.loads((root / "sessions.json").read_text())) == {"stream01", "stream02"}
