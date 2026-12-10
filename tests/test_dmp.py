"""The `dmp` kind: a study's first ma-DMP, from the answers to its questions."""

import json

import pytest
from faire.templates import render_dmp
from faire.validate import validate

from conftest import ROOT, VERSION

DERIVED = ["bids", "study"]
CASES = {
    "defaults": ({}, ["dicoms", "beh"], ["fmriprep", "smriprep", "mriqc"],
                 [["dicoms", "beh"], ["beh"]]),
    "diffusion": ({"streams": "[dicoms]", "mri_data": "[anat, dwi]"}, ["dicoms"],
                  ["smriprep", "mriqc", "qsiprep", "qsirecon"], [["dicoms"]]),
    "meg": ({"streams": "[beh, ephys, dicoms]"}, ["dicoms", "ephys", "beh"],
            ["smriprep", "mriqc"], [["dicoms", "beh"], ["ephys", "beh"], ["beh"]]),
    "behavior": ({"streams": "[beh]"}, ["beh"], [], [["beh"]]),
}


def plan(**answers):
    doc = json.loads(render_dmp(str(ROOT), VERSION, answers, defaults=True))
    assert validate(doc) == []
    return doc["dmp"], {d["dataset_id"]["identifier"]: d for d in doc["dmp"]["dataset"]}


@pytest.mark.parametrize("case", CASES)
@pytest.mark.parametrize("release", ["none", "huggingface", "s3"])
def test_plan(case, release):
    answers, streams, derivatives, sets = CASES[case]
    dmp, datasets = plan(release=release, **answers)
    assert sorted(datasets) == sorted([*streams, *derivatives, *DERIVED])
    assert sorted(dmp["faire"]["session_sets"]) == sorted(sets)
    assert [r["identifier"] for r in datasets["bids"]["related_identifier"]] == streams
    pins = {(d["faire"]["template"]["repository"], d["faire"]["template"]["version"])
            for d in datasets.values()}
    assert len(pins) == 1 and pins.pop()[0] == str(ROOT)
    released = {ident for ident, d in datasets.items()
                for dist in d.get("distribution", []) if dist["faire"]["stage"] == "release"}
    assert released == (set() if release == "none" else {*derivatives, *DERIVED})


def test_answers():
    _, datasets = plan(instruments_dicoms="Prisma1@BC, Skyra2@mtl",
                       release="huggingface", hf_organisation="lab", hf_prefix="x")
    assert [t["faire"] for t in datasets["dicoms"]["technical_resource"]] == [
        {"instrument_id": "Prisma1", "site": "BC"}, {"instrument_id": "Skyra2", "site": "mtl"}]
    urls = [datasets[i]["distribution"][-1]["access_url"] for i in ("bids", "study")]
    assert urls == ["https://huggingface.co/datasets/lab/x.bids",
                    "https://huggingface.co/datasets/lab/x"]


@pytest.mark.parametrize("answers", [
    {"streams": "[]"},
    {"instruments_dicoms": "scanner"},
    {"session_sets": '["beh"]'},
    {"derivatives": "[qsirecon]", "mri_data": "[anat, dwi]"},
    {"local_storage": "/data"},
])
def test_refused_answers(answers):
    with pytest.raises(Exception, match="cannot render"):
        plan(**answers)
