"""Small sample data of one session for each covered stream, as received by `faire index`:
one item `sub-<subject>_ses-<session>/` per stream, named as the streams' item pattern expects.

DICOMs are a real Siemens session (the production heudiconv heuristic reads Siemens private
headers), read from `DATA` and not part of the repository; the other streams are generated.
"""

from __future__ import annotations

import csv
import datetime as dt
import os
import shutil
from pathlib import Path

import numpy as np

# Siemens session: one directory per series (MPRAGE, resting-state BOLD). Default `tests/data`.
DATA = Path(os.environ.get("FAIRE_BIDS_TEST_DATA", Path(__file__).with_name("data")))
# The dicom stream finds its instrument in the headers: ManufacturerModelName +
# DeviceSerialNumber of the sample session, as the ma-DMP must declare it.
DICOM_INSTRUMENT = "TrioTim35390"
# The production heuristic names a BOLD series without `task-` in its description, and phys2bids
# any recording, as the rest task.
TASK, TASK_WITHOUT_BOLD = "rest", "quiz"
TR = 2.5  # seconds, of the sample BOLD series
VOLUMES = 9  # BOLD volumes kept, to keep conversion fast


def item_name(subject: str, session: str) -> str:
    return f"sub-{subject}_ses-{session}"


def has_dicoms() -> bool:
    return DATA.is_dir() and any(DATA.rglob("*.dcm"))


def dicoms(dest: Path, subject: str, session: str) -> None:
    """The sample session, with `PatientName` set to the item name (the production heuristic
    takes subject and session from it) and the BOLD series cut to `VOLUMES` volumes."""
    import pydicom

    if not has_dicoms():
        raise FileNotFoundError(f"no sample DICOMs in {DATA} (set FAIRE_BIDS_TEST_DATA)")
    series: dict[str, list[tuple[int, Path, pydicom.Dataset]]] = {}
    for path in sorted(DATA.rglob("*.dcm")):
        ds = pydicom.dcmread(path)
        series.setdefault(ds.SeriesInstanceUID, []).append((int(ds.InstanceNumber), path, ds))
    for files in series.values():
        files.sort(key=lambda f: f[0])
        if "MOSAIC" in files[0][2].ImageType:
            files[VOLUMES:] = []
        for _, path, ds in files:
            ds.PatientName = item_name(subject, session)
            target = dest / path.relative_to(DATA).parent.name / path.name
            target.parent.mkdir(parents=True, exist_ok=True)
            ds.save_as(target)


def physio(dest: Path, subject: str, session: str) -> None:
    """A LabChart text export at 100 Hz covering the BOLD run, with a trigger per volume."""
    dest.mkdir(parents=True)
    rate, seconds = 100, VOLUMES * TR + 2
    t = np.arange(int(rate * seconds)) / rate
    trigger = ((t % TR) < 0.05) & (t < VOLUMES * TR)
    resp = np.sin(2 * np.pi * 0.25 * t)
    cardiac = np.sin(2 * np.pi * 1.1 * t) ** 21
    header = [
        "Interval=\t0.01 s",
        "ExcelDateTime=\t4.6023375000000000e+04\t01/01/2026 09:00:00.000000",
        "TimeFormat=\tStartOfBlock",
        "DateFormat=\t",
        "ChannelTitle=\tTrigger\tRespiration\tCardiac",
        "Range=\t10.000 V\t10.000 V\t10.000 V",
        "UnitName=\t*\t*\t*",
        "TopValue=\t*\t*\t*",
        "BottomValue=\t*\t*\t*",
    ]
    lines = [f"{x:.2f}\t{5.0 * g:.3f}\t{r:.4f}\t{c:.4f}"
             for x, g, r, c in zip(t, trigger, resp, cardiac, strict=True)]
    name = f"{item_name(subject, session)}_task-{TASK}_physio.txt"
    (dest / name).write_text("\n".join(header + lines) + "\n")


def ephys(dest: Path, subject: str, session: str) -> None:
    """A FIF EEG recording of task `TASK` (two channels, 250 Hz, 10 s), named for the
    `mieeg2bids --regex` of the bids template: `<task>_raw.fif`."""
    import mne

    dest.mkdir(parents=True)
    rate, seconds = 250, 10
    t = np.arange(rate * seconds) / rate
    data = np.stack([20e-6 * np.sin(2 * np.pi * 10 * t + i) for i in range(2)])
    info = mne.create_info(["Fz", "Cz"], rate, "eeg")
    raw = mne.io.RawArray(data, info, verbose="error")
    # dated, as acquisition systems do: `anonymize` needs a date in scans.tsv to rewrite
    raw.set_meas_date(dt.datetime(2024, 1, 15, 10, tzinfo=dt.UTC))
    raw.save(dest / f"{TASK}_raw.fif", verbose="error")


def beh(dest: Path, subject: str, session: str) -> None:
    """Task logs exported as BIDS tables, as the behavior converter imports them: events of
    the BOLD task (replacing heudiconv's stub next to the run) and a task without imaging."""
    dest.mkdir(parents=True)
    prefix = item_name(subject, session)
    rows = [[trial * 2.0, 1.0, "go" if trial % 2 else "stop",
             f"{0.4 + trial / 10:.2f}" if trial % 2 else "n/a"] for trial in range(4)]
    for task, suffix in ((TASK, "events"), (TASK_WITHOUT_BOLD, "beh")):
        with (dest / f"{prefix}_task-{task}_{suffix}.tsv").open("w", newline="") as out:
            writer = csv.writer(out, delimiter="\t", lineterminator="\n")
            writer.writerow(["onset", "duration", "trial_type", "response_time"])
            writer.writerows(rows)


STREAMS = {"dicoms": dicoms, "physio": physio, "ephys": ephys, "beh": beh}


def received(root: Path, stream: str, subject: str, session: str) -> Path:
    """The directory `faire index` reads for ``stream``: one item of the session."""
    item = root / stream / item_name(subject, session)
    shutil.rmtree(item, ignore_errors=True)
    STREAMS[stream](item, subject, session)
    return root / stream
