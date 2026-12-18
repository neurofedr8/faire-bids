"""`sample_entities`: a sample is a subject and session (default), or a subject alone."""

import json
import re

import pytest
from faire.templates import render_dmp
from faire.validate import validate

from conftest import ROOT, VERSION, render

RULED = ["bids", "fmriprep", "smriprep", "mriqc", "qsiprep", "qsirecon", "aslprep", "nibabies"]
STATUS = ("status-file", "status-key", "status-value", "status-sidecar")


def plan(**answers):
    doc = json.loads(render_dmp(str(ROOT), VERSION, answers, defaults=True))
    assert validate(doc) == []
    return doc["dmp"], {d["dataset_id"]["identifier"]: d for d in doc["dmp"]["dataset"]}


def config(tmp_path, kind, **answers):
    if kind == "qsirecon":
        answers.setdefault("source", "qsiprep")
    return (render(kind, tmp_path / kind, **answers) / ".datalad" / "config").read_text()


def rules(text):
    """The configuration without its comments."""
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))


@pytest.mark.parametrize("answer, entities", [
    ({}, ["subject", "session"]),
    ({"sample_entities": "subject+session"}, ["subject", "session"]),
    ({"sample_entities": "subject"}, ["subject"]),
])
def test_plan(answer, entities):
    dmp, datasets = plan(**answer)
    assert dmp["faire"]["sample_entities"] == entities
    for ident in set(datasets) - {"study"}:
        data = datasets[ident]["faire"]["template"]["data"]
        assert data["sample_entities"] == "+".join(entities)


@pytest.mark.parametrize("kind", ["dicom-stream", "beh-stream"])
@pytest.mark.parametrize("mode, pattern, place", [
    ("subject+session", "sub-(?P<subject>[A-Za-z0-9]+)_ses-(?P<session>[A-Za-z0-9]+)"
                        "(?P<pilot>_pilot)?", "sub-{subject}/ses-{session}"),
    ("subject", "sub-(?P<subject>[A-Za-z0-9]+)(?P<pilot>_pilot)?", "sub-{subject}"),
])
def test_stream_defaults(tmp_path, kind, mode, pattern, place):
    path = render(kind, tmp_path / kind, sample_entities=mode)
    heuristic = (path / ".faire" / "heuristic.yml").read_text()
    assert f"item_pattern: '{pattern}'" in heuristic
    entities = {m for m in re.findall(r"\(\?P<(\w+)>", pattern)} - {"pilot"}
    assert entities == set(mode.split("+"))
    assert place in (path / "README.md").read_text()


@pytest.mark.parametrize("kind", RULED)
def test_rules_with_sessions(tmp_path, kind):
    text = config(tmp_path, kind)
    assert "{session}" in rules(text)
    assert "status-file" not in text


@pytest.mark.parametrize("kind", RULED)
def test_rules_without_sessions(tmp_path, kind):
    text = config(tmp_path, kind, sample_entities="subject")
    # `sessionwise` is a value of the tools' anatomical reference option, not a session entity
    assert not re.search(r"ses-|session", rules(text).replace("sessionwise", ""))
    assert "[faire]\n\tstatus-file = participants.tsv" in text
    assert all(key in text for key in STATUS)
    inputs = [line for line in text.splitlines() if "faire-input" in line]
    assert inputs and all("sub-{subject}" in line for line in inputs
                          if "dataset_description" not in line)


def test_rules_without_sessions_have_no_repeated_line(tmp_path):
    for kind in RULED:
        lines = [x for x in rules(config(tmp_path, kind, sample_entities="subject")).splitlines()
                 if "faire-artifact" in x]
        assert len(lines) == len(set(lines)), kind


def test_bids_commands_without_sessions(tmp_path):
    text = config(tmp_path, "bids", sample_entities="subject")
    assert "-sub {subject}\n" in text  # phys2bids
    assert "--regex '^sub-(?P<subject>{subject})/(?P<task>[a-z]+)_raw" in text
    assert "{inputs}/.. ." in text  # the subject directory is one level up from the item
    assert "--participant-label {subject} --report-dir" in text  # deface
    assert "--subject {subject}\n" in text  # anonymize dates
    assert "sub-{subject}/sub-{subject}_scans.tsv" in text
    with_sessions = config(tmp_path / "s", "bids")
    assert "{inputs}/../.. ." in with_sessions and "-ses {session}" in with_sessions
