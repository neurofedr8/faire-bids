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
    "perfusion": ({"streams": "[dicoms]", "mri_data": "[anat, perf]"}, ["dicoms"],
                  ["smriprep", "aslprep", "mriqc"], [["dicoms"]]),
    "meg": ({"streams": "[beh, ephys, dicoms]"}, ["dicoms", "ephys", "beh"],
            ["smriprep", "mriqc"], [["dicoms", "beh"], ["ephys", "beh"], ["beh"]]),
    "behavior": ({"streams": "[beh]"}, ["beh"], [], [["beh"]]),
}


def plan(**answers):
    doc = json.loads(render_dmp(str(ROOT), VERSION, answers, defaults=True))
    assert validate(doc) == []
    return doc["dmp"], {d["dataset_id"]["identifier"]: d for d in doc["dmp"]["dataset"]}


@pytest.mark.parametrize("case", CASES)
@pytest.mark.parametrize("release_url", [
    "", "https://huggingface.co/datasets/lab/x.{dataset_id}",
    "s3://s3.amazonaws.com/bucket/x/{dataset_id}"])
def test_plan(case, release_url):
    answers, streams, derivatives, sets = CASES[case]
    dmp, datasets = plan(release_url=release_url, **answers)
    assert sorted(datasets) == sorted([*streams, *derivatives, *DERIVED])
    assert sorted(dmp["faire"]["session_sets"]) == sorted(sets)
    assert [r["identifier"] for r in datasets["bids"]["related_identifier"]] == streams
    pins = {(d["faire"]["template"]["repository"], d["faire"]["template"]["version"])
            for d in datasets.values()}
    assert len(pins) == 1 and pins.pop()[0] == str(ROOT)
    released = {ident for ident, d in datasets.items()
                for dist in d.get("distribution", []) if dist["faire"]["stage"] == "release"}
    assert released == (set() if not release_url else {*derivatives, *DERIVED})


def test_stores():
    """The design table of `restricted-content`: streams to the sensitive store only, raw BIDS
    split by the restriction tag, derivatives to the open store; opposite `wanted` expressions."""
    _, datasets = plan(release_url="https://huggingface.co/datasets/lab/x.{dataset_id}")
    tagged = "metadata=distribution-restrictions=*"

    def stores(ident):
        return {d["title"]: (d["faire"]["stage"], d["faire"]["wanted"])
                for d in datasets[ident]["distribution"] if d["faire"]["stage"] != "release"}

    for stream in ("dicoms", "beh"):
        assert stores(stream) == {"Sensitive storage": ("collection", "anything")}
    assert stores("bids") == {"Site storage": (["collection", "accepted"], f"not {tagged}"),
                              "Sensitive storage": ("collection", tagged)}
    for derivative in ("fmriprep", "smriprep", "mriqc"):
        assert stores(derivative) == {"Site storage": (["collection", "accepted"], "anything")}
    for ident in ("bids", "fmriprep", "study"):  # the public release never gets tagged content
        released = [d for d in datasets[ident]["distribution"] if d["faire"]["stage"] == "release"]
        assert [d["faire"]["wanted"] for d in released] == [f"not {tagged}"]


def test_answers():
    _, datasets = plan(instruments_dicoms="Prisma1@BC, Skyra2@mtl",
                       release_url="https://huggingface.co/datasets/lab/x.{dataset_id}/")
    assert [t["faire"] for t in datasets["dicoms"]["technical_resource"]] == [
        {"instrument_id": "Prisma1", "site": "BC"}, {"instrument_id": "Skyra2", "site": "mtl"}]
    urls = [datasets[i]["distribution"][-1]["access_url"] for i in ("bids", "study")]
    assert urls == ["https://huggingface.co/datasets/lab/x.bids",
                    "https://huggingface.co/datasets/lab/x.study"]


S3 = "datalad-annex::?type=S3&encryption=none&bucket="


@pytest.mark.parametrize("release_url, location", [
    ("s3://s3.amazonaws.com/my.bucket/mystudy/{dataset_id}",
     "my.bucket&fileprefix=mystudy/bids/"),
    ("s3://s3.example.org/bucket/{dataset_id}",
     "bucket&fileprefix=bids/&host=s3.example.org&protocol=https&port=443"),
    ("s3://minio:9000/mystudy.{dataset_id}/",
     "mystudy.bids&host=minio&protocol=https&port=9000"),
    ("s3://s3.example.org/mystudy.{dataset_id}/myprefix",
     "mystudy.bids&fileprefix=myprefix/&host=s3.example.org&protocol=https&port=443"),
])
def test_s3_release(release_url, location):
    _, datasets = plan(release_url=release_url)
    assert datasets["bids"]["distribution"][-1]["access_url"] == S3 + location


GROUP = "66980ecfc1e12a49c8f0e42d"
HF = "https://huggingface.co/datasets/lab/x.{dataset_id}"


def released(datasets):
    return [d["faire"] for ds in datasets.values() for d in ds.get("distribution", [])
            if d["title"] == "Public release"]


def test_hf_resource_group():
    _, datasets = plan(release_url=HF, hf_resource_group=GROUP)
    found = released(datasets)
    assert found and all(f["resource_group"] == GROUP for f in found)


def test_hf_resource_group_empty():
    _, datasets = plan(release_url=HF)
    assert released(datasets) and all("resource_group" not in f for f in released(datasets))


@pytest.mark.parametrize("answers", [
    {"streams": "[]"},
    {"instruments_dicoms": "scanner"},
    {"session_sets": '["beh"]'},
    {"derivatives": "[qsirecon]", "mri_data": "[anat, dwi]"},
    {"local_storage": "/data"},
    {"release_url": "https://huggingface.co/datasets/lab/x"},
    {"release_url": "s3://{dataset_id}"},
    {"release_url": "https://example.org/{dataset_id}"},
    {"release_url": HF, "hf_resource_group": "my-group"},
    {"release_url": "s3://s3.example.org/bucket/{dataset_id}", "hf_resource_group": GROUP},
])
def test_refused_answers(answers):
    with pytest.raises(Exception, match="cannot render"):
        plan(**answers)
