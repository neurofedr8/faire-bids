"""Fixtures of the faire-bids tests: an isolated git configuration, template rendering, and
the test ma-DMP derived from the collection's example `madmp.json`."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

import faire  # noqa: F401  (drops DataLad progress updates from the captured logs)

from sampledata import DICOM_INSTRUMENT

ROOT = Path(__file__).resolve().parents[1]

# Tests must not depend on the developer's git configuration.
_GITCONFIG = Path(tempfile.mkdtemp(prefix="faire-bids-tests-")) / "gitconfig"
_GITCONFIG.write_text("[user]\n\tname = faire-bids tests\n\temail = tests@example.org\n"
                      "[init]\n\tdefaultBranch = main\n"
                      # the container store resolves to a private address on the lab network
                      f"[annex \"security\"]\n\tallowed-ip-addresses = "
                      f"{os.environ.get('FAIRE_BIDS_TEST_ANNEX_IPS', '10.10.10.25')}\n")
os.environ["GIT_CONFIG_GLOBAL"] = str(_GITCONFIG)
os.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]

# Datasets of the example ma-DMP the test covers. The bids rules run as a study has them;
# only the streams out of scope are emptied.
STREAMS = ("dicoms", "physio", "ephys", "beh")
# Answers of `bids` naming each stream; a stream out of scope is emptied and its dataset dropped.
STREAM_ANSWERS = {"dicoms": "dicom_stream", "physio": "physio_stream", "ephys": "ephys_stream",
                  "beh": "beh_stream"}
ALWAYS_EMPTY = {"eyetrack_stream": "", "mrs_stream": ""}
INSTRUMENTS = {"dicoms": DICOM_INSTRUMENT}
# `meta` of a plan with a contact and nothing else
EMPTY_META = {"contact": {"name": "x", "mbox": "x@example.org"}, "description": "",
              "authors": [], "license": "", "funding": [], "external_sources": []}


# Templates render at HEAD of this checkout; copier includes uncommitted changes then.
VERSION = "HEAD"


def study_dmp(root: Path, streams: tuple[str, ...] = STREAMS,
              session_sets: list[list[str]] | None = None) -> dict:
    """The example ma-DMP restricted to the datasets of ``streams`` (plus study and bids), with
    storage under ``root`` and every template at this checkout's HEAD, uncommitted changes
    included."""
    covered = ("study", "bids", *streams)
    doc = json.loads((ROOT / "madmp.json").read_text())
    if session_sets is not None:
        doc["dmp"]["faire"]["session_sets"] = session_sets
    else:  # the example's sets, restricted to the streams under test
        kept = {tuple(s for s in names if s in streams)
                for names in doc["dmp"]["faire"]["session_sets"]} - {()}
        doc["dmp"]["faire"]["session_sets"] = [list(s) for s in sorted(kept)]
    datasets = [d for d in doc["dmp"]["dataset"] if d["dataset_id"]["identifier"] in covered]
    for d in datasets:
        ident = d["dataset_id"]["identifier"]
        template = d["faire"]["template"]
        template["repository"], template["version"] = str(ROOT), VERSION
        related = [r for r in d.get("related_identifier", []) if r["identifier"] in covered]
        if related:
            d["related_identifier"] = related
        else:
            d.pop("related_identifier", None)
        for dist in d["distribution"]:
            store = "release-ria" if dist["faire"]["stage"] == "release" else (
                "sensitive-ria" if dist["title"] == "Sensitive storage" else "ria")
            dist["access_url"] = f"ria+file://{root / store}"
        if ident in INSTRUMENTS:
            d["technical_resource"][0]["faire"]["instrument_id"] = INSTRUMENTS[ident]
        if ident == "bids":
            template["data"].update(ALWAYS_EMPTY)
            template["data"].update({a: "" for s, a in STREAM_ANSWERS.items()
                                     if s not in streams})
    doc["dmp"]["dataset"] = datasets
    return doc


def render(kind: str, dest: Path, **answers) -> Path:
    """Render the template of ``kind`` at HEAD, with what faire provides to a stream."""
    from copier import run_copy

    data = {"kind": kind, "dataset_id": kind, "title": kind, "site": "a",
            "instrument_id": "TODO", "instance": "a_TODO", "meta": EMPTY_META, **answers}
    run_copy(str(ROOT), str(dest), data=data, vcs_ref=VERSION, defaults=True,
             quiet=True, unsafe=False)
    return dest
