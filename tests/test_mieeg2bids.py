"""The `mieeg2bids` rule of the bids template, run as a study runs it, on MNE's sample recording.

The recording is `sample_audvis_trunc_raw.fif` of the MNE testing data (the one MNE-BIDS' own
tests convert), given a participant's identity and an experimenter, so that the anonymization
has something to remove. The command is the one rendered from the template (`--anonymize
$MIEEG2BIDS_DAYSBACK`) and runs in the collection's `mieeg2bids` image. Needs Apptainer, that
image (`FAIRE_BIDS_TEST_MIEEG2BIDS_IMAGE`, default the sibling `bids-containers` clone) and,
once, network access for the recording (cached in MNE's data directory).
"""

from __future__ import annotations

import datetime as dt
import os
import re
import shlex
import shutil
import subprocess
import urllib.request
from pathlib import Path

import pytest

from conftest import ROOT, render

pytestmark = pytest.mark.skipif(shutil.which("apptainer") is None, reason="needs Apptainer")

IMAGE = Path(os.environ.get("FAIRE_BIDS_TEST_MIEEG2BIDS_IMAGE",
                            ROOT.parent / "bids-containers/images/mieeg2bids.sif"))
SAMPLE_URL = ("https://raw.githubusercontent.com/mne-tools/mne-testing-data/master/"
              "MEG/sample/sample_audvis_trunc_raw.fif")
SUBJECT, SESSION, TASK = "01", "eeg1", "audvis"
DAYSBACK = 33000  # large enough to give dates before 1925, as `mieeg2bids` asks
# What identifies the participant and the lab in the recording (not in MNE's sample).
IDENTITY = {"his_id": "XQ7731", "first_name": "Ada", "last_name": "Lovelace",
            "birthday": dt.date(1990, 5, 17), "sex": 2, "hand": 1}
EXPERIMENTER = "Dr Secretname"
LEAKS = ["XQ7731", "Ada", "Lovelace", EXPERIMENTER]


def mne_sample() -> Path:
    """The MNE testing data's sample recording: in MNE's data directory if the testing dataset
    is there, else downloaded once next to it."""
    import mne

    data = Path(mne.get_config("MNE_DATA", str(Path.home() / "mne_data")))
    path = data / "MNE-testing-data/MEG/sample/sample_audvis_trunc_raw.fif"
    if not path.is_file():
        path = data / "faire-bids-tests/sample_audvis_trunc_raw.fif"
        if not path.is_file():
            path.parent.mkdir(parents=True, exist_ok=True)
            try:
                with urllib.request.urlopen(SAMPLE_URL, timeout=60) as src:
                    part = path.with_suffix(".part")
                    part.write_bytes(src.read())
                    part.rename(path)
            except OSError as error:
                pytest.skip(f"MNE sample recording not available: {error}")
    return path


@pytest.fixture(scope="module")
def image() -> Path:
    # a placeholder (an unfetched annexed file) is not an image
    if not IMAGE.is_file() or IMAGE.stat().st_size < 10_000_000:
        pytest.skip(f"no mieeg2bids image at {IMAGE} (FAIRE_BIDS_TEST_MIEEG2BIDS_IMAGE)")
    return IMAGE


@pytest.fixture(scope="module")
def command(tmp_path_factory) -> str:
    """`faire-cmd` of the template's mieeg2bids rule, with the placeholders faire fills in."""
    rendered = render("bids", tmp_path_factory.mktemp("template") / "bids",
                      ephys_stream="ephys", dicom_stream="", physio_stream="",
                      beh_stream="", eyetrack_stream="", mrs_stream="")
    out = subprocess.run(
        ["git", "config", "-f", str(rendered / ".datalad/config"),
         "datalad.containers.mieeg2bids.faire-cmd"], capture_output=True, text=True, check=True)
    cmd = out.stdout.strip().format(subject=SUBJECT, session=SESSION, inputs="INPUTS")
    assert "--anonymize $MIEEG2BIDS_DAYSBACK" in cmd, cmd
    return cmd


@pytest.fixture(scope="module")
def source(tmp_path_factory) -> Path:
    """The ephys stream's session directory, as `faire index` leaves it: `sub-01/ses-eeg1/`
    with the recording named for the rule's regex; the recording carries an identity."""
    import mne

    root = tmp_path_factory.mktemp("sourcedata")
    session = root / f"sub-{SUBJECT}" / f"ses-{SESSION}"
    session.mkdir(parents=True)
    raw = mne.io.read_raw_fif(mne_sample(), preload=True, verbose="error")
    raw.info["subject_info"] = dict(IDENTITY)
    raw.info["experimenter"] = EXPERIMENTER
    raw.save(session / f"{TASK}_raw.fif", verbose="error")
    return session


def convert(image: Path, command: str, source: Path, output: Path, daysback: str | None,
            anonymize: bool = True) -> subprocess.CompletedProcess:
    """The rule's command in the image, from ``output``, as `faire run` runs it."""
    text = command.replace("INPUTS", str(source))
    text = text.replace("$MIEEG2BIDS_DAYSBACK", daysback or "")
    if not anonymize:
        text = text.replace("--anonymize", "").replace(daysback or "", "")
    output.mkdir(parents=True, exist_ok=True)
    return subprocess.run(
        ["apptainer", "exec", "-e", "--bind", f"{source.parent.parent}:{source.parent.parent}:ro",
         "--pwd", str(output), "--bind", f"{output}:{output}", str(image), *shlex.split(text)],
        capture_output=True, text=True, cwd=output)


@pytest.fixture(scope="module")
def anonymized(image, command, source, tmp_path_factory) -> Path:
    output = tmp_path_factory.mktemp("bids-anonymized")
    result = convert(image, command, source, output, str(DAYSBACK))
    assert result.returncode == 0, result.stdout + result.stderr
    return output


def original_date() -> dt.datetime:
    import mne

    return mne.io.read_raw_fif(mne_sample(), verbose="error").info["meas_date"]


def table(path: Path) -> list[dict[str, str]]:
    import csv

    with path.open() as handle:
        return list(csv.DictReader(handle, delimiter="\t"))


def session_dir(output: Path) -> Path:
    return output / f"sub-{SUBJECT}" / f"ses-{SESSION}"


def test_recording_converted(anonymized):
    """The sample recording is a MEG one: it lands in `meg/` of the session, with the task from
    the file name and a participants row for the subject."""
    meg = session_dir(anonymized) / "meg"
    assert (meg / f"sub-{SUBJECT}_ses-{SESSION}_task-{TASK}_meg.fif").is_file(), \
        sorted(p.name for p in meg.glob("*"))
    rows = table(anonymized / "participants.tsv")
    assert [r["participant_id"] for r in rows] == [f"sub-{SUBJECT}"]


def test_dates_shifted(anonymized):
    """`acq_time` is the recording's date moved back by DAYSBACK days (time of day kept),
    before 1925."""
    scans = table(session_dir(anonymized) / f"sub-{SUBJECT}_ses-{SESSION}_scans.tsv")
    assert len(scans) == 1
    acquired = dt.datetime.fromisoformat(scans[0]["acq_time"].rstrip("Z"))
    original = original_date().replace(tzinfo=None)
    assert acquired.year < 1925, acquired
    assert acquired.date() == (original - dt.timedelta(days=DAYSBACK)).date()
    assert acquired.time() == original.time().replace(microsecond=acquired.microsecond)


def test_original_date_absent(anonymized):
    """No text file of the dataset carries the recording's date, in any common spelling."""
    day = original_date()
    spellings = [day.strftime(f) for f in ("%Y-%m-%d", "%Y%m%d", "%Y/%m/%d")]
    for path in anonymized.rglob("*"):
        if path.is_file() and path.suffix in {".tsv", ".json", ".txt", ".md", ""}:
            text = path.read_text(errors="ignore")
            for spelling in spellings:
                assert spelling not in text, f"{spelling} in {path.relative_to(anonymized)}"


def test_converted_recording_anonymous(anonymized):
    """The written FIF has the shifted date and no identity: neither the participant's names,
    id and birthday nor the experimenter."""
    import mne

    fif = session_dir(anonymized) / "meg" / f"sub-{SUBJECT}_ses-{SESSION}_task-{TASK}_meg.fif"
    info = mne.io.read_info(fif, verbose="error")
    assert info["meas_date"].year < 1925, info["meas_date"]
    assert info["experimenter"] != EXPERIMENTER, info["experimenter"]
    subject = info["subject_info"] or {}  # MNE replaces what it anonymizes by a placeholder
    for key in ("his_id", "first_name", "last_name", "birthday"):
        assert subject.get(key) != IDENTITY[key], subject


def test_no_identity_anywhere(anonymized):
    """Nothing of the participant's identity is in any file of the dataset, binary ones
    included, or in a path."""
    needles = [s.encode() for s in LEAKS]
    for path in anonymized.rglob("*"):
        rel = str(path.relative_to(anonymized))
        assert not any(s in rel for s in LEAKS), rel
        if path.is_file():
            data = path.read_bytes()
            for needle in needles:
                assert needle not in data, f"{needle.decode()} in {rel}"


def test_participants_without_birth_date(anonymized):
    """participants.tsv has no column holding the birth date or names."""
    header = table(anonymized / "participants.tsv")[0]
    assert not {"birthday", "birth_date", "first_name", "last_name", "name"} & set(header), header
    for value in header.values():
        assert not re.search(r"1990", value), header


def test_unanonymized_conversion_keeps_the_date(image, command, source, tmp_path):
    """Control: without `--anonymize` the same conversion keeps the recording's date, so the
    checks above can fail."""
    result = convert(image, command, source, tmp_path / "bids", None, anonymize=False)
    assert result.returncode == 0, result.stdout + result.stderr
    scans = table(session_dir(tmp_path / "bids") / f"sub-{SUBJECT}_ses-{SESSION}_scans.tsv")
    assert str(original_date().year) in scans[0]["acq_time"], scans


def test_fails_without_daysback(image, command, source, tmp_path):
    """MIEEG2BIDS_DAYSBACK unset: the rule fails and writes no recording, rather than
    converting without anonymization."""
    result = convert(image, command, source, tmp_path / "bids", None)
    assert result.returncode != 0
    assert not list((tmp_path / "bids").rglob("*_meg.fif"))
