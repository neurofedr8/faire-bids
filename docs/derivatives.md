# Derivatives

One dataset per derivative, at `derivatives/<dataset id>` in the study. Each processes one
session on its own branch from its source dataset, on `preproc-runner`, with the container
and resources below, and is checked by `bids-validator` before merge. The derivatives
offered depend on the MRI data of the study: `anat` (sMRIPrep, MRIQC), `func` (fMRIPrep),
`dwi` (QSIPrep, QSIRecon), `perf` (ASLPrep). NiBabies replaces fMRIPrep and sMRIPrep for infants.

## Workflow

```mermaid
flowchart TD
    raw[(rawbids)] -- sMRIPrep --> smr[smriprep]
    raw -- fMRIPrep --> fmr[fmriprep]
    raw -- QSIPrep --> qsip[qsiprep]
    raw -. "preview: runs while rawbids session is open" .-> iqc[mriqc]
    qsip -- QSIRecon --> qrec[qsirecon]
    smr -- "FreeSurfer (hsvs specs)" --> qrec
    smr -. "optional: reuse anatomicals" .-> fmr
```

Each derivative opens a session when its source merges (`mriqc`: when the source session
settles) and processes only that session. Solid arrows are sources in the ma-DMP
(`IsDerivedFrom`) and the template answers; the dotted `smriprep` to `fmriprep` arrow is not
configured by default: see [Reuse sMRIPrep outputs](#reuse-smriprep-outputs).

## Per modality

| Modality | Derivative | Tool and version | Source | Resources, timeout |
|---|---|---|---|---|
| anat | `smriprep` | [sMRIPrep](https://www.nipreps.org/smriprep/) via fMRIPrep 25.2.5 `--anat-only`, sessionwise anatomical reference; also writes FreeSurfer to `sourcedata/freesurfer` | `bids` | 8 CPU, 24 G, 16 h |
| func | `fmriprep` | [fMRIPrep](https://fmriprep.org) 25.2.5, resampling level, first-lexicographic anatomical reference; FreeSurfer to `sourcedata/freesurfer` | `bids` | 16 CPU, 48 G, 36 h |
| dwi | `qsiprep` | [QSIPrep](https://qsiprep.readthedocs.io) 26.0.0, sessionwise anatomical reference, `output_resolution` answer (default 2 mm) | `bids` | 16 CPU, 64 G, 48 h |
| dwi | `qsirecon` | [QSIRecon](https://qsirecon.readthedocs.io) 26.0.0, `recon_spec` answer (default `mrtrix_multishell_msmt_ACT-hsvs`); `*-hsvs` specs read FreeSurfer from `freesurfer_source` (default `smriprep`) | `qsiprep` | 16 CPU, 48 G, 24 h |
| perf | `aslprep` | [ASLPrep](https://aslprep.readthedocs.io) 26.0.3 | `bids` | 8 CPU, 32 G, 24 h |
| func | `nibabies` | [NiBabies](https://nibabies.readthedocs.io) 25.2.1, infant age read from `participants.tsv` or `sessions.tsv`; FreeSurfer to `sourcedata/freesurfer` | `bids` | 16 CPU, 64 G, 48 h |
| any image | `mriqc` | [MRIQC](https://mriqc.readthedocs.io) 24.0.2, image quality metrics and reports | `bids` | 8 CPU, 16 G, 6 h |

`qsirecon` requires `qsiprep` and `smriprep`. sMRIPrep runs from the fMRIPrep image, at the
same version as `fmriprep`, so that fMRIPrep can reuse its outputs.

Each derivative also:

- publishes the session's HTML reports as CI artifacts and links them from the pull request;
- needs the CI variable `FS_LICENSE` (FreeSurfer license, type *file*), except MRIQC;
- runs on a session when its inputs exist: the session's `dataset_description.json` and files,
  and the images of its modality (`func/*_bold.nii.gz`, `dwi/*_dwi.nii.gz`, `perf/*_asl.nii.gz`, `anat/*_T1w.nii.gz`).

## Preview dataset

`mriqc` is a *preview* dataset (`"preview": true` in the ma-DMP): it runs as soon as the
session settles in `rawbids`, so its reports inform the review of the raw session, and it merges
once the `rawbids` session did. Adding events or physio to the session does not rerun it.

## Checks

| Dataset | `bids-validator` | Configuration |
|---|---|---|
| `fmriprep`, `smriprep`, `qsiprep`, `aslprep`, `nibabies` | blocking, collection and release | none |
| `mriqc` | blocking, collection and release | `.faire/bids-validator.json` |
| `qsirecon` | advisory: reconstruction outputs are only partly covered by BIDS-Derivatives | none |

A study-specific check on a derivative is added like
[one on raw BIDS](conversion.md#add-a-study-specific-check).

## Customize a tool's parameters

The tool's arguments are the `faire-cmd` line of its entry, in `.datalad/config`. Edit it on the
dataset's `base` branch (`faire init` does not overwrite it, and `update` carries it to the
sessions). To skip slice timing correction in fMRIPrep, add `--ignore slicetiming` (fMRIPrep's
option is `--ignore`, with choices `fieldmaps`, `medic`, `slicetiming`, `sbref`, `t2w`, `flair`,
`fmap-jacobian`; there is no `--skip`):

```diff
 [datalad "containers.fmriprep"]
-	faire-cmd = sourcedata/bids . participant --participant-label {subject} --session-label {session} --subject-anatomical-reference first-lex --level resampling --skip-bids-validation --fs-license-file /opt/fs_license.txt -w /tmp/work --notrack
+	faire-cmd = sourcedata/bids . participant --participant-label {subject} --session-label {session} --subject-anatomical-reference first-lex --level resampling --ignore slicetiming --skip-bids-validation --fs-license-file /opt/fs_license.txt -w /tmp/work --notrack
```

- `--ignore` takes several values: write it after the positional arguments, as above, or a
  value list would swallow `sourcedata/bids . participant`. Several aspects: `--ignore slicetiming fieldmaps`.
- `{subject}` and `{session}` are filled by faire; keep them. Check a tool's options with
  its own `--help`: `faire-cmd` is passed to the container as is.
- Resources (`faire-sbatch`, `faire-timeout`) and the container (`image`) are lines of the same
  entry; the tool version also belongs in `dataset_description.json`.
- Use the same arguments for every session of a study: change them on `base` before the first
  session. A rule is rerun when its inputs change, not when its command does, so sessions
  already processed keep their results.
- To change the default for every study, edit `fmriprep/.datalad/config.jinja` in this
  template.

## Reuse sMRIPrep outputs

fMRIPrep reads precomputed anatomical derivatives with `--derivatives`
(`--derivatives smriprep=<path>`; it replaces the former `--anat-derivatives`, and the page
documents it as experimental), and FreeSurfer outputs from `--fs-subjects-dir`. By default
`fmriprep` and `smriprep` each compute their own anatomical processing from `bids`. To make
`fmriprep` reuse `smriprep`:

```mermaid
flowchart LR
    raw[(rawbids)] -- sMRIPrep --> smr["smriprep<br/>sub-X/ses-Y, sourcedata/freesurfer"]
    smr -- "sourcedata/smriprep" --> fmr["fmriprep: --derivatives smriprep=…<br/>--fs-subjects-dir …"]
    raw -- "sourcedata/bids: BOLD" --> fmr
```

1. In `dmp.json`, add `smriprep` next to `bids` in the `IsDerivedFrom` sources of `fmriprep`
   (as `qsirecon` does with `qsiprep` and `smriprep`).
2. In `.datalad/config` of `fmriprep` on `base`, add the source, its inputs and the
   arguments. Inputs are required before the rule runs, so fMRIPrep waits for the merged
   sMRIPrep session:

```diff
 [datalad "containers.fmriprep"]
-	faire-sourcedata = bids
+	faire-sourcedata = bids
+	faire-sourcedata = smriprep
+	faire-input = sourcedata/smriprep/sub-{subject}/ses-{session}/**
+	faire-input = sourcedata/smriprep/sourcedata/freesurfer/sub-{subject}_ses-{session}/**
-	faire-cmd = sourcedata/bids . participant ... --subject-anatomical-reference first-lex ...
+	faire-cmd = sourcedata/bids . participant ... --subject-anatomical-reference sessionwise --derivatives smriprep=sourcedata/smriprep --fs-subjects-dir sourcedata/smriprep/sourcedata/freesurfer ...
```

(`...` stands for the rest of the line, unchanged.) Keep the anatomical reference identical
in both datasets: sMRIPrep runs `sessionwise`, so fMRIPrep must too, instead of `first-lex`
which combines sessions. fMRIPrep's other `faire-input` lines on `bids` stay.

**QSIPrep cannot reuse these outputs.** The documentation of QSIPrep (current development
version, 26.3; the pinned 26.0.0 documentation was not available) shows no option to read
sMRIPrep or fMRIPrep anatomicals: it computes its own anatomical reference (`--anat-modality`,
`--subject-anatomical-reference`). What `smriprep` provides to the DWI chain is FreeSurfer, read
by `qsirecon` for `*-hsvs` reconstruction specs (`freesurfer_source`). Verify this against the
release you pin before a study depends on it.
