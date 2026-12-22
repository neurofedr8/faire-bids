# From sourcedata to a BIDS session

In `rawbids` (template `bids`), each session is converted on its own branch `convert/<sample>`
by the rules below, then checked, reviewed and merged into `dev` with `faire merge`. Rules and
checks are container entries of `.datalad/config`; see [Rules and checks](https://neurofedr8.github.io/faire/rules/)
for the keys and [Stages, branches and release](https://neurofedr8.github.io/faire/lifecycle/) for the life of a session.

## Workflow of a session

```mermaid
flowchart LR
    subgraph src [sourcedata streams]
        dcm[(dicoms)]
        eph[(ephys)]
        mrs[(mrs)]
        phy[(physio)]
        eye[(eyetracking)]
        beh[(beh)]
    end
    subgraph conv ["convert/&#60;sample&#62; (sensitive-runner)"]
        heu[heudiconv]
        mie[mieeg2bids]
        s2n[spec2nii]
        p2b[phys2bids]
        e2b[eye2bids]
        b2b[beh2bids]
        gru[gradunwarp]
        def[deface]
        ano[anonymize]
    end
    dcm --> heu
    eph --> mie
    mrs --> s2n
    phy --> p2b
    eye --> e2b
    beh --> b2b
    heu --> p2b & e2b & b2b & gru
    gru --> def
    heu & mie --> ano
    conv --> checks{{"checks: completeness, bids-validator, bids-validator-full, forbids, study checks"}}
    checks -- blocking checks pass --> review[human approval]
    review -- faire merge --> dev[(dev)]
```

Streams of a session arrive independently: each push to a stream opens or updates the session
branch, and the rules whose inputs exist run. `faire-after` edges (arrows between rules) apply
only when both rules are planned.

## Conversion

A rule is planned once its inputs exist, and runs after the rules named by `faire-after`.
Each present stream adds its rule; without a stream (`*_stream` answer empty) the rule is
absent.

| Order | Rule | Reads (`sourcedata/<stream>/…/sub-X/ses-Y`) | Writes in the session | Tool |
|---|---|---|---|---|
| 1 | `heudiconv` | DICOM stream | anat, func, dwi, fmap…, `scans.tsv`, `sessions.tsv`, top-level `participants.tsv`, task JSONs | heudiconv, default heuristic from the collection |
| 1 | `mieeg2bids` | ephys stream | `meg/`, `eeg/`, `ieeg/`, `participants.tsv` | MNE-BIDS |
| 1 | `spec2nii` | MRS stream | `mrs/` | spec2nii |
| 2 | `phys2bids` | physio stream | `*_physio.*` next to the BOLD runs | phys2bids |
| 2 | `eye2bids` | eye-tracking stream (`*.edf`) | `func/*_recording-eye*_physio.*` | eye2bids, metadata `.faire/eye2bids_metadata.yml` |
| 2 | `beh2bids` | behavioral stream | `func/*_events.*`, `beh/` | study script of the collection |
| 2 | `gradunwarp` | the session's images tagged `rec-ND` (every datatype) | the same images with `rec-gradunwarp`, next to them | gradunwarp-bids, coefficients `gradunwarp_gradfile` |
| 3 | `deface` | the session's `anat/*.nii.gz`, in place | same files, defaced | skullduggery |
| 3 | `anonymize` | the session's `scans.tsv` | same file | `dates.py`: `acq_time` relative to the participant's first scan (1800-01-01) |

Order 1 rules read the sources only; order 2 rules run after `heudiconv` when there is a DICOM
stream; `deface` runs after `gradunwarp` too, to cover the unwarped images; `anonymize` runs after `heudiconv` and `mieeg2bids`, so it sees every row added to
`scans.tsv`.

Constraints worth knowing:

- Rules of one session run in parallel and must write different files. Files that several
  rules touch are merged across sessions by faire's [merge drivers](https://neurofedr8.github.io/faire/lifecycle/)
  (`shared/gitattributes`), not by rule outputs.
- Conversions, defacing and `anonymize` run on `sensitive-runner`: they read undefaced, dated data.
- Converters are pinned in the shared conversion collection (`faire "collection.tools"`) and
  the ReproNim collection. Change the version of a tool by changing its `image` and the version
  in `dataset_description.json`.

## Checks

Checks do not modify the dataset. They run in the faire image (or a container) once nothing is
due on the session, at the stage given by `faire-stage`: `collection` (the session pull
request), `accepted` (after merge into `dev`), `release`. A blocking check that fails prevents
`faire merge`; an advisory one only warns.

Checks run once nothing is due, and a check with `faire-after` waits for the one it names:

```mermaid
flowchart LR
    comp[completeness] --> merge
    bv["bids-validator<br/>git part, git-only-runner"] --> bvf["bids-validator-full<br/>annexed content, preproc-runner"] --> merge
    fb["forbids<br/>needs .forbids"] --> merge
    mine["study checks"] --> merge
    merge{{"all blocking checks passed?"}} -- yes --> appr[approval, faire merge]
```

| Check | Level | Stage | What it verifies | Runner |
|---|---|---|---|---|
| `completeness` | blocking, built in | collection | every stream of a `session_sets` entry has arrived or was marked missing (`faire mark`) | git-only |
| `bids-validator` | blocking | collection, release | first pass on the git part: `--ignoreNiftiHeaders`, with `.faire/bids-validator.json` (tolerates missing `scans.tsv` columns and not-yet-fetched `events.tsv`) | git-only |
| `bids-validator-full` | blocking | collection, after `bids-validator` | second pass on the session's annexed content (NIfTI headers, `events.tsv`); `.faire/bids-validator-full.json` no longer ignores missing events: a functional run needs its events to merge; runs on the de-identified session | preproc |
| `forbids` | blocking (advisory on pilots) | collection | series and sidecar values of anat, func, dwi, swi, fmap, eeg and meg match the protocol learned from pilots | git-only |

- **forbids** is dormant until `.forbids` is merged into `base`. `forbids init` runs after each
  merge into `pilot`, and faire proposes its output as a draft pull request to edit (tolerances,
  optional series). See [forbids](https://github.com/UNFmontreal/forbids) and the README of
  this repository.
- `.bidsignore` lists non-BIDS files the validator skips (localizers, scouts, `*_dup-*`).
- Derivatives run their own `bids-validator`; see [Derivatives](derivatives.md).

Run the checks of a stage on a session branch by hand:

```sh
faire test --stage collection                 # all applicable checks
faire test --stage collection --check forbids # one check
```

## Add a study-specific check

Edit `.datalad/config` on the `base` branch of `rawbids`; `faire init` does not overwrite it, and
`update` carries it to every session. A check is a container entry with `faire-check`; its
program is either

- a **script** in the dataset itself, run by the faire image's Python (stdlib and what the
  image's virtualenv has, `pydicom` included): `image` names the script and `cmdexec`
  runs it; `{python}` is `python3`; or
- a **container image** (`.sif` of a collection) when the check needs other packages: `cmdexec =
  apptainer exec -e {img} {cmd}`, like `forbids`.

Example: the events of the study's `stroop` task have the expected columns, trial count and
response values.

```ini
[datalad "containers.stroop-events"]
	image = code/checks/stroop_events.py
	cmdexec = {python} {img} {cmd}
	faire-check = blocking
	faire-stage = collection
	faire-config = .faire/stroop.json
	faire-input = sub-{subject}/ses-{session}/func/*_task-stroop_*events.tsv
	faire-cmd = sub-{subject}/ses-{session}
	faire-runner = sensitive-runner
	faire-after = bids-validator
```

and `code/checks/stroop_events.py`:

```python
import csv, glob, json, sys

expected = json.load(open(".faire/stroop.json"))   # {"columns": [...], "trials": 120, "responses": ["left", "right", "n/a"]}
errors = []
for path in glob.glob(f"{sys.argv[1]}/func/*_task-stroop_*events.tsv"):
    with open(path) as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    if not rows or list(rows[0]) != expected["columns"]:
        errors.append(f"{path}: columns {list(rows[0]) if rows else 'none'}")
    if len(rows) != expected["trials"]:
        errors.append(f"{path}: {len(rows)} trials, expected {expected['trials']}")
    bad = {r["response"] for r in rows} - set(expected["responses"])
    if bad:
        errors.append(f"{path}: unexpected responses {sorted(bad)}")
sys.exit("\n".join(errors) or 0)   # non-zero exit fails the check; the text is shown in the job
```

How faire runs it:

- It applies only when every `faire-config` file exists (parameters kept in git, so the
  check stays dormant until they are added) and a `faire-input` pattern matches a file of the
  session. Otherwise it is listed as `not applicable`.
- `faire-input` files are fetched first, from the annex, so a check that reads annexed
  `events.tsv` needs `sensitive-runner`; one that reads only sidecars and other git content can
  use `git-only-runner`.
- The command runs at the dataset's root, with `{subject}` and `{session}` filled and the
  environment variables `FAIRE_SAMPLE`, `FAIRE_STAGE` and `FAIRE_WAIVED` (output patterns of
  streams a reviewer marked missing or partial: skip those).
- It must leave the worktree unchanged. A report may be written if `faire-artifact` names it
  (see [Reports](https://neurofedr8.github.io/faire/rules/#reports)).
- `faire-after` orders it after another check, so that the costly one runs only if the cheap
  one passed. Use `faire-check = advisory` while a check is being tuned.

Test it on a session branch with `faire test --stage collection --check stroop-events`. For a
check useful to every study of this template, add the entry to `bids/.datalad/config.jinja`
instead, under the copier condition of its stream.
