# BIDS template collection for faire

Copier templates for the datasets of a neuroimaging study, versioned together. The `kind`
answer selects the template:

| `kind` | Dataset | Containers | bids-validator |
|---|---|---|---|
| `dicom-stream` | DICOM exports, one folder per session; instrument from the DICOM headers | none | none |
| `physio-stream` | physiological recordings, one folder per session | none | none |
| `eyetracking-stream` | eye-tracking EDF files, one folder per session | none | none |
| `mrs-stream` | raw MRS files, one folder per session | none | none |
| `ephys-stream` | MEG, EEG and iEEG recordings of any mix, one folder per session | none | none |
| `beh-stream` | behavioral recordings (task logs, responses), one folder per session | none | none |
| `bids` | raw BIDS from DICOM (heudiconv), physio (phys2bids), eye-tracking (eye2bids), MRS (spec2nii), MEG/EEG/iEEG (MNE-BIDS) and behavioral (study script) streams, defaced; protocol compliance learned from pilots (forbids) | shared conversion collection (TODO) | blocking |
| `fmriprep` | fMRIPrep derivatives of `bids` | ReproNim | blocking |
| `smriprep` | anatomical derivatives of `bids` (fMRIPrep `--anat-only`) | ReproNim | blocking |
| `mriqc` | MRIQC image quality metrics and reports of `bids`, a preview dataset (runs while a session is under review) | ReproNim | blocking |
| `qsiprep` | QSIPrep derivatives of `bids` | ReproNim | blocking |
| `aslprep` | ASLPrep derivatives of `bids` (arterial spin labeling, `perf`) | ReproNim | blocking |
| `nibabies` | NiBabies derivatives of `bids` (infant fMRI and anatomical) | ReproNim | blocking |
| `qsirecon` | QSIRecon derivatives of `qsiprep` (and FreeSurfer of `smriprep`) | ReproNim | advisory |
| `bids-study` | the BIDS [study dataset](https://bids-specification.readthedocs.io/en/stable/common-principles.html#study-dataset) (`DatasetType: study`) | none | none |

All templates enable DataLad fake dates and process one session per pull request.

The study follows the BIDS study layout: raw BIDS at path `rawbids`, each derivative at
`derivatives/<dataset id>`. Derivatives' `SourceDatasets` assume that layout
(`../../rawbids/`, or `../<source>/` for derivatives of derivatives). Sourcedata streams
have no path in the superdataset; each derived dataset links them under its own
`sourcedata/`.

## Workflows

How the datasets of [`madmp-mri.json`](madmp-mri.json) and [`madmp-meg.json`](madmp-meg.json)
are linked and trigger each other. Solid arrows carry data, labelled with the command or the
conversion tool (a rule of the receiving dataset); dotted arrows are pipelines triggered by a
push. Each session is converted on its own branch `convert/<sample>` and reaches `dev` through
review and `faire merge`. MRIQC is a preview dataset (`"preview": true` in the ma-DMP): it
processes a session as soon as the session settles in `rawbids`, so its reports inform that
review, and merges once the `rawbids` session merged.

Protocol compliance: with a DICOM or electrophysiology stream, `rawbids` checks each session
with [forbids](https://github.com/UNFmontreal/forbids) against a configuration learned from
the pilots. Each merge into `pilot` runs `forbids init`, whose output (`.forbids/`) faire
proposes to `base` as a draft pull request; edit it there (tolerances, optional series) before
merging, and later proposals keep those edits. The `forbids` check is not planned until that
configuration is merged. When no pilot session exists for a scanner, a reviewer runs the
manual `use-as-pilot` job on a regular session: it is merged into `pilot`, stays open, and is
checked again once the proposal is merged. forbids knows the anat, func, dwi, swi, fmap, eeg
and meg datatypes only.

### MRI

```mermaid
flowchart TD
    scanner([MRI scanner]) -- faire index --> dicoms[(dicoms)]
    taskpc([task computer]) -- faire index --> beh[(beh)]

    subgraph rawbids [rawbids]
        direction TB
        rsession["convert/#60;sample#62;"] -- "bids-validator, completeness, review, faire merge" --> rdev[dev]
    end
    dicoms -. "push: update opens or updates the session" .-> rsession
    beh -. "push: update opens or updates the session" .-> rsession
    dicoms -- "heudiconv, gradunwarp, then deface (skullduggery), anonymize dates" --> rsession
    beh -- "beh2bids (after heudiconv)" --> rsession

    subgraph fmriprep ["derivatives/fmriprep"]
        fsession["convert/#60;sample#62;"] -- "bids-validator, review, faire merge" --> fdev[dev]
    end
    subgraph smriprep ["derivatives/smriprep"]
        ssession["convert/#60;sample#62;"] -- "bids-validator, review, faire merge" --> sdev[dev]
    end
    subgraph mriqc ["derivatives/mriqc (preview)"]
        qsession["convert/#60;sample#62;"] -- "bids-validator, review, faire merge after rawbids" --> qdev[dev]
    end
    rdev -. "merge: update opens sessions" .-> fsession & ssession
    rdev -- fMRIPrep --> fsession
    rdev -- sMRIPrep --> ssession
    rsession -. "settled: update opens or updates the preview" .-> qsession
    rsession -- MRIQC --> qsession

    rdev & fdev & sdev & qdev -- faire release --> study[["study: rel/#60;version#62; → main, tagged"]]
```

### MEG, EEG and iEEG

```mermaid
flowchart TD
    meg([MEG / EEG / iEEG system]) -- faire index --> ephys[(ephys)]
    taskpc([task computer]) -- faire index --> beh[(beh)]
    scanner([MRI scanner]) -- "faire index (anatomical session)" --> dicoms[(dicoms)]

    subgraph rawbids [rawbids]
        direction TB
        rsession["convert/#60;sample#62;"] -- "bids-validator, completeness, review, faire merge" --> rdev[dev]
    end
    ephys -. "push: update opens or updates the session" .-> rsession
    beh -. "push: update opens or updates the session" .-> rsession
    dicoms -. "push: update opens or updates the session" .-> rsession
    ephys -- "mieeg2bids (MNE-BIDS)" --> rsession
    beh -- beh2bids --> rsession
    dicoms -- "heudiconv, gradunwarp, then deface (skullduggery), anonymize dates" --> rsession

    subgraph smriprep ["derivatives/smriprep"]
        ssession["convert/#60;sample#62;"] -- "bids-validator, review, faire merge" --> sdev[dev]
    end
    rdev -. "merge: update opens sessions" .-> ssession
    rdev -- sMRIPrep --> ssession

    rdev & sdev -- faire release --> study[["study: rel/#60;version#62; → main, tagged"]]
```

A session is complete when its streams match one of the plan's `session_sets`: in both files,
an MRI or MEG session with its behavioral logs, or behavioral logs alone; in `madmp-meg.json`
also an MRI session of DICOMs alone, the anatomical scan for source localization of the MEG
data, which sMRIPrep processes. An EEG session held
apart from the MRI session gets its own branch; EEG recorded in the scanner joins the MRI
session, which needs a set holding both streams, as in [`madmp.json`](madmp.json).

## Samples: subject or subject and session

A sample is what one pull request converts. The `sample_entities` answer, asked by `dmp` and
written to `dmp.faire.sample_entities`, is `subject+session` (default: `sub-X/ses-Y`, one session
per pull request) or `subject` (`sub-X`, all the data of a subject in one pull request). The `dmp`
template passes it to every dataset, and it sets:

- the default `item_pattern` and `place_format` of the streams, below;
- the paths of the rules of `bids` and of the derivatives, and the session arguments of their
  commands (`-ses`, `--session-label`, `--session-id`, `--session`), left out without sessions;
- the status table of the sources: `sub-{subject}/sub-{subject}_sessions.tsv` with sessions,
  else a column of `participants.tsv` (`faire.status-*` in the dataset configuration).

A dataset whose answers lack `sample_entities` keeps `subject+session`. Changing it for an
existing study rewrites every rule path: choose it before the first `faire init`.

## Streams

`faire index <stream> <directory>` adds each top-level entry of the directory as one item,
using `.faire/heuristic.py` (static, `shared/heuristic.py`), configured by `.faire/heuristic.yml`, rendered
from these answers:

- `item_pattern`: regex on the item's identifier; its named groups are the sample entities,
  plus optional `instrument` and `pilot`. Default: `sub-<subject>_ses-<session>[_pilot]`, or `sub-<subject>[_pilot]` for `subject` samples.
- `entities_from`: the identifier `item_pattern` matches: `dicom` (default for
  `dicom-stream`; the value of DICOM tag `dicom_entities_tag`, default `PatientName`, in the
  item's first DICOM file, needs `pydicom` where indexing runs) or `name` (default otherwise;
  the item name).
- `instrument_from`: `dicom` (default for `dicom-stream`; formats `dicom_instrument_format`,
  default `{ManufacturerModelName}{DeviceSerialNumber}`, needs `pydicom` where indexing
  runs), `name` (the `instrument` group), or `single` (default otherwise; the stream's only
  instrument).
- `place_format`: placement in the instance, default `sub-{subject}/ses-{session}` (`sub-{subject}`
  for `subject` samples). The `bids` rules read `sourcedata/<stream>/*/sub-{subject}/ses-{session}/*`:
  change both together.

Instrument identifiers in the ma-DMP must be what the heuristic returns.

## ma-DMP entities used

The entities of the ma-DMP schema that the example DMPs fill, with the `faire` extension
fields. Only the fields faire reads are listed; one `dataset` is a stream or a BIDS dataset
(its `faire.template.data.kind` tells which).

```mermaid
erDiagram
    DMP ||--|| CONTACT : has
    DMP ||--|| DMP_ID : "identified by"
    DMP ||--|| FAIRE_DMP : extends
    DMP ||--|{ DATASET : describes
    CONTACT ||--|| CONTACT_ID : "identified by"
    DATASET ||--|| DATASET_ID : "identified by"
    DATASET ||--o{ RELATED_IDENTIFIER : "derived from"
    DATASET ||--o{ TECHNICAL_RESOURCE : "acquired on"
    DATASET ||--|{ DISTRIBUTION : "stored in"
    DATASET ||--|| FAIRE_DATASET : extends
    DISTRIBUTION ||--|| HOST : "hosted by"
    DISTRIBUTION ||--|| FAIRE_DISTRIBUTION : extends
    TECHNICAL_RESOURCE ||--|| FAIRE_RESOURCE : extends
    FAIRE_DATASET ||--|| TEMPLATE : "built from"

    DMP {
        string title
        string language
        string created
        string modified
        string ethical_issues_exist
    }
    CONTACT {
        string name
        string mbox
    }
    DMP_ID {
        string identifier
        string type
    }
    CONTACT_ID {
        string identifier
        string type
    }
    FAIRE_DMP {
        list sample_entities "subject, session or subject"
        list session_sets "streams acquired together"
    }
    DATASET {
        string title
        string personal_data
        string sensitive_data
    }
    DATASET_ID {
        string identifier "dataset name"
        string type
    }
    RELATED_IDENTIFIER {
        string identifier "source dataset"
        string relation_type "IsDerivedFrom"
        string type
    }
    TECHNICAL_RESOURCE {
        string name
    }
    FAIRE_RESOURCE {
        string instrument_id
        string site
    }
    DISTRIBUTION {
        string title
        string data_access
        string access_url
    }
    HOST {
        string title
        string url
    }
    FAIRE_DISTRIBUTION {
        string stage "collection, accepted, release"
        string wanted
    }
    FAIRE_DATASET {
        string path
        bool preview
    }
    TEMPLATE {
        string repository
        string version
        object data "kind, *_stream, source, ..."
    }
```

## Use from a ma-DMP

Start a study's plan from a few questions: streams and instruments, samples (subject or subject and session), MRI data, session sets,
derivatives, local storage and public release.

```
faire bootstrap https://github.com/neurofedr8/faire-bids.git dmp.json --vcs-ref main
```

`--vcs-ref main` is needed until a release newer than `v0.1.0`.

The `dmp` kind pins every dataset to the version used; edit `dmp.json` for anything else.
Without DICOMs, `bids` has no heudiconv, defacing or `anonymize` rule.

The `anonymize` rule (`code/containers/src/anonymize/dates.py`, on `sensitive-runner`) runs after
heudiconv and `mieeg2bids`: the `acq_time` values of the session's `scans.tsv` become relative to the
participant's first anonymized session (`1800-01-01`), keeping intervals and times of day, and the
restriction is lifted from the new file so derivative rules can read it. Two sessions of a new
participant anonymized at the same time each take their own first scan as origin.

[`madmp.json`](madmp.json) is a starting ma-DMP for a whole study: DICOM, physio,
eye-tracking, raw MRS, electrophysiology and behavioral streams, raw BIDS, the four derivatives and the study dataset, all from this
collection. Replace every
`TODO` and `example.org` value, and drop the streams and derivatives the study does not
have (with their answers and sources). Check it with `faire validate madmp.json`.
Smaller starting points: [`madmp-mri.json`](madmp-mri.json) (DICOM and behavioral streams,
raw BIDS, fMRIPrep, sMRIPrep and MRIQC) and [`madmp-meg.json`](madmp-meg.json)
(electrophysiology, DICOM and behavioral streams, raw BIDS and sMRIPrep), each with the study
dataset.

Pin every dataset of the study to the same tag and select its kind:

```json
"faire": {
  "template": {
    "repository": "https://example.org/faire-templates-bids",
    "version": "v0.1.0",
    "data": {"kind": "qsirecon"}
  },
  "path": "derivatives/qsirecon"
}
```

Sources in the ma-DMP (`IsDerivedFrom`) must match the template answers: `source`, and for
`qsirecon` with a `*-hsvs` spec, `freesurfer_source`. The streams of `bids`
(`dicom_stream`, `physio_stream`, `eyetrack_stream`, `mrs_stream`, `ephys_stream`, `beh_stream`) must be its sources;
leave the physio, eye-tracking, MRS, electrophysiology or behavioral stream empty to drop its rule.

## Merging sessions

Sessions are converted on separate branches and write the same tables and sidecars.
`shared/gitattributes` assigns faire's merge drivers: tables are merged by their first column,
JSON files by object key, and a disagreement stops the merge. `participants.tsv` instead keeps
the values of the first merged session; the heudiconv conversion records each session's age in
the subject's `sessions.tsv`. Annexed tables (`scans`, `events`, `beh`, time series) are not merged this way:
each belongs to one session. The CI image needs a faire version with `faire merge-driver`;
without the drivers git merges these files as text and conflicts.

## CI requirements

- Runners tagged `sensitive-runner`, `preproc-runner`, `git-only-runner` and `faire-runner`,
  see [Platform setup](docs/setup.md#runners). A plan still giving the removed `runner` answer
  must drop it, or a second `faire init` reports a difference.
- `FS_LICENSE`: GitLab CI variable of type *file* holding the FreeSurfer license.

## Before a first release

- `bids/.datalad/config`: URL and revision of the shared conversion collection, image paths
  of heudiconv, phys2bids, eye2bids, spec2nii, mne-bids, beh2bids, forbids, bids-validator and the defacing tool,
  and the defacing command. `images/forbids.sif` is built by that collection's CI from
  `recipes/forbids.def` (a pinned PyPI release).
- Default heuristics (`heuristic`, `phys2bids_heuristic`, `eye2bids_metadata`, `ephys_script`, `beh_script`) in
  that collection.

Layout: `copier.yml` holds the questions of every kind; `shared/` holds the files several
templates use, linked from each template directory. Shared dotfiles are linked as
`.gitignore.jinja` and `.gitattributes.jinja`: git does not follow symlinked `.gitignore`
and `.gitattributes`, and the suffix keeps them from applying to this repository.
