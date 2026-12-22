"""The rules of `bids` for the streams a study has."""

import pytest
from datalad.api import create
from faire import templates
from faire.rules import load

from conftest import render

ANSWERS = ("dicom_stream", "physio_stream", "eyetrack_stream", "mrs_stream", "ephys_stream",
           "beh_stream")


@pytest.mark.parametrize("streams", [("beh_stream",), ("ephys_stream", "beh_stream"),
                                     ("dicom_stream",), ANSWERS])
def test_rules(tmp_path, streams):
    answers = {name: name.removesuffix("_stream") if name in streams else "" for name in ANSWERS}
    rendered = render("bids", tmp_path / "rendered", **answers)
    ds = create(path=str(tmp_path / "ds"), result_renderer="disabled")
    templates.merge(ds, rendered)
    rules, _ = load(ds)  # refuses `faire-after` naming a rule that is not there
    assert all(all(rule.sources) for rule in rules.values())
    assert (("heudiconv" in rules) == ("dicom_stream" in streams) == ("gradunwarp" in rules)
            == ("deface" in rules) == ("anonymize" in rules))
