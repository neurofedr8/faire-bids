"""heudiconv's DataLad integration appends any of these lines that `.gitattributes` lacks, after
every other rule, where they override ours: all of them must already be there."""

from pathlib import Path

HEUDICONV_LINES = [
    "* annex.largefiles=(largerthan=100kb)",
    "*.json annex.largefiles=nothing",
    "*.txt annex.largefiles=nothing",
    "*.tsv annex.largefiles=nothing",
    "*.nii.gz annex.largefiles=anything",
    "*.tgz annex.largefiles=anything",
    "*_scans.tsv annex.largefiles=anything",
]


def test_heudiconv_appends_nothing():
    lines = (Path(__file__).parents[1] / "shared" / "gitattributes").read_text().splitlines()
    assert [line for line in HEUDICONV_LINES if line not in lines] == []
