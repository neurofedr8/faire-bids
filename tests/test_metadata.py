"""`dataset_description.json` and READMEs filled from the ma-DMP's `meta`."""

import json

import pytest

from conftest import render

KINDS = {"bids": "README", "bids-study": "README.md"}
FULL_META = {
    "contact": {"name": "Ann", "mbox": "ann@example.org"},
    "description": "Scans of a phantom.",
    "authors": ["Ann", "Bo \"B\" O'Hara"],
    "license": "CC0-1.0",
    "funding": ["https://funder.example, G1"],
    "external_sources": ["10.1234/x", "https://example.org/data"],
}


@pytest.mark.parametrize("kind", KINDS)
def test_empty_metadata(tmp_path, kind):
    out = render(kind, tmp_path / "out")
    described = json.loads((out / "dataset_description.json").read_text())
    assert described["Authors"] == ["TODO: authors"]
    assert not {"License", "Funding", "SourceDatasets"} & set(described)
    readme = (out / KINDS[kind]).read_text()
    assert "TODO: describe the" in readme and "Contact: x <x@example.org>" in readme


@pytest.mark.parametrize("kind", KINDS)
def test_full_metadata(tmp_path, kind):
    title = 'The "phantom" study'
    out = render(kind, tmp_path / "out", meta=FULL_META, title=title)
    described = json.loads((out / "dataset_description.json").read_text())
    assert described["Name"] == title
    assert described["Authors"] == FULL_META["authors"]
    assert described["License"] == "CC0-1.0"
    assert described["Funding"] == FULL_META["funding"]
    assert described["SourceDatasets"] == [{"DOI": "10.1234/x"},
                                           {"URL": "https://example.org/data"}]
    assert "Scans of a phantom." in (out / KINDS[kind]).read_text()
