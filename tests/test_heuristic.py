"""The shared indexing heuristic, as rendered for each stream, reads the sample data the way the
`bids` rules expect it (no conversion; runs without Apptainer)."""

import importlib.util
import json

import pytest
from sampledata import DICOM_INSTRUMENT, has_dicoms, received

from conftest import study_dmp

KINDS = {"dicoms": "dicom-stream", "physio": "physio-stream", "ephys": "ephys-stream",
         "beh": "beh-stream"}


def load_heuristic(rendered):
    path = rendered / ".faire" / "heuristic.py"
    spec = importlib.util.spec_from_file_location(f"heuristic_{rendered.name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("stream", sorted(KINDS))
def test_sample_item(stream, tmp_path):
    from conftest import render

    if stream == "dicoms" and not has_dicoms():
        pytest.skip("no sample DICOMs (see sampledata.DATA)")
    rendered = render(KINDS[stream], tmp_path / "rendered", instrument_id="Single01")
    heuristic = load_heuristic(rendered)
    [item] = received(tmp_path / "in", stream, "01", "01").iterdir()
    expected = DICOM_INSTRUMENT if stream == "dicoms" else "Single01"
    assert heuristic.instrument(item) == expected
    entities = heuristic.entities(item)
    assert entities == {"subject": "01", "session": "01"}
    # where the bids rules read: sourcedata/<stream>/*/sub-{subject}/ses-{session}/*
    assert heuristic.place(item, entities) == "sub-01/ses-01"
    assert heuristic.pilot(item, entities) is False


def test_dmp_is_valid(tmp_path):
    from click.testing import CliRunner

    from faire.cli import main

    path = tmp_path / "dmp.json"
    path.write_text(json.dumps(study_dmp(tmp_path)))
    result = CliRunner().invoke(main, ["validate", str(path)])
    assert result.exit_code == 0, result.output
