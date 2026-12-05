"""The shared indexing heuristic, as rendered for each stream, reads the sample data the way the
`bids` rules expect it (no conversion; runs without Apptainer)."""

import importlib.util
import json

import pytest

from conftest import study_dmp
from sampledata import DICOM_INSTRUMENT, has_dicoms, received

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


def _dicom_file(path, **fields):
    """A DICOM file (no pixel data) with header ``fields``."""
    from pydicom.dataset import Dataset, FileMetaDataset
    from pydicom.uid import ExplicitVRLittleEndian, generate_uid

    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = "1.2.840.10008.5.1.4.1.1.4"  # MR image storage
    meta.MediaStorageSOPInstanceUID = generate_uid()
    meta.TransferSyntaxUID = ExplicitVRLittleEndian
    ds = Dataset()
    ds.file_meta = meta
    ds.SOPClassUID = meta.MediaStorageSOPClassUID
    ds.SOPInstanceUID = meta.MediaStorageSOPInstanceUID
    for name, value in fields.items():
        setattr(ds, name, value)
    path.parent.mkdir(parents=True, exist_ok=True)
    ds.save_as(path, enforce_file_format=True)


def _dicom_item(path, patient_name):
    """An item whose first files are not usable: a text file and a DICOM file without the
    patient or scanner tags (like a DICOMDIR), then the image header carrying ``patient_name``."""
    path.mkdir(parents=True)
    (path / "0_notes.txt").write_text("not a DICOM file")
    _dicom_file(path / "DICOMDIR")
    _dicom_file(path / "series" / "1.dcm", PatientName=patient_name,
                ManufacturerModelName="Prisma_fit", DeviceSerialNumber="166001")
    return path


def test_entities_from_dicom_tag(tmp_path):
    from conftest import render

    heuristic = load_heuristic(render("dicom-stream", tmp_path / "rendered"))
    item = _dicom_item(tmp_path / "in" / "export_2026-12-05_1234", "sub-02_ses-3_pilot")
    entities = heuristic.entities(item)
    assert entities == {"subject": "02", "session": "3"}
    assert heuristic.pilot(item, entities) is True
    assert heuristic.instrument(item) == "Prismafit166001"


def test_entities_from_dicom_tag_mismatch(tmp_path):
    from conftest import render

    heuristic = load_heuristic(render("dicom-stream", tmp_path / "rendered"))
    item = _dicom_item(tmp_path / "in" / "sub-01_ses-01", "ANON^SUBJECT")
    with pytest.raises(ValueError, match=r"'ANON\^SUBJECT' \(sub-01_ses-01\) does not match"):
        heuristic.entities(item)


def test_entities_from_name(tmp_path):
    from conftest import render

    rendered = render("dicom-stream", tmp_path / "rendered", entities_from="name")
    heuristic = load_heuristic(rendered)
    item = _dicom_item(tmp_path / "in" / "sub-04_ses-1", "ANON^SUBJECT")
    assert heuristic.entities(item) == {"subject": "04", "session": "1"}


def test_no_dicom_with_tags(tmp_path):
    from conftest import render

    heuristic = load_heuristic(render("dicom-stream", tmp_path / "rendered"))
    item = tmp_path / "in" / "sub-01_ses-01"
    item.mkdir(parents=True)
    _dicom_file(item / "DICOMDIR")
    with pytest.raises(ValueError, match="no DICOM file with the tags PatientName"):
        heuristic.entities(item)
