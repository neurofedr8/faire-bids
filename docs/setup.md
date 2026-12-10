# Platform setup

What must exist before `faire init`. See also
[faire with GitLab](https://neurofedr8.github.io/faire/gitlab/).

## GitLab

- A root group for the study.
- An access token with the `api` scope, Maintainer or Owner on that group.

## Runners

- Tagged with each dataset's `runner` answer. A bootstrapped plan uses `preproc-runner` and
  `qc-runner` for derivatives; the default, used by raw BIDS, is `default-runner`.
- Able to run Apptainer. With the Docker executor this needs a privileged container.
- With access to the storage named in the plan's distributions, e.g. the RIA store mounted at
  its path.

!!! note "TODO"
    Example runner `config.toml`, CPU, memory and disk needs of each processing step.

## CI/CD variables

Set on the root group, under *Settings > CI/CD > Variables*.

| Variable | Needed | Value |
|---|---|---|
| `FAIRE_GITLAB_TOKEN` | always | the access token, masked |
| `FAIRE_IMAGE` | always | `ghcr.io/neurofedr8/faire-bids:latest` |
| `FS_LICENSE` | fmriprep, smriprep, qsiprep, qsirecon | variable of type **File** holding the [FreeSurfer license](https://surfer.nmr.mgh.harvard.edu/registration.html) |
| `HF_TOKEN` | Hugging Face release | token with write access to the organisation |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | S3 storage | keys of the bucket |
| `FAIRE_CACHE_RUNNER` | optional | tag of the runner filling the local collection cache |

`FAIRE_COLLECTION_CACHE` is not a group variable: set it in the runner's `config.toml`.

To run a processing step by hand, outside CI, set `FS_LICENSE` to the path of the license file:

```sh
export FS_LICENSE=/path/to/license.txt
```

## Your machine

[git](https://git-scm.com/), [git-annex](https://git-annex.branchable.com/install/) and faire:

```sh
uv tool install git+https://github.com/neurofedr8/faire
```
