# Platform setup

What must exist before `faire init`. See also
[faire with GitLab](https://neurofedr8.github.io/faire/gitlab/).

## GitLab

- A root group for the study.
- An access token with the `api` scope, Maintainer or Owner on that group.

## Runners

Each entry of the templates names the tag of its job. faire's own jobs take the tags given by
the CI variables `FAIRE_GIT_RUNNER` and `FAIRE_DATA_RUNNER`, which the templates set to
`git-only-runner` and `faire-runner`.

| Tag | Jobs | Reaches |
|---|---|---|
| `git-only-runner` | faire's git jobs (`faire-plan`, `update`, `status`, `merge`, ...), `forbids-init`, `forbids`, the `bids-validator` checks | git only |
| `faire-runner` | sync, release, tag, verify | every storage it copies or checks |
| `sensitive-runner` | conversions of `bids`, defacing | the sensitive sourcedata |
| `preproc-runner` | derivative rules, MRIQC included, `bids-validator-full` | defaced raw BIDS and derivatives |

One runner can hold several tags, e.g. all four on a single machine. To change one study's
tag, edit `.datalad/config` on the dataset's `base` branch: `update` carries it to the
sessions, and running `faire init` again does not overwrite it.

- All runners that process need Apptainer, `git-only-runner` included. With the Docker
  executor the job container gets the `/dev/fuse` device and no seccomp or AppArmor profile
  (`--docker-devices`, `--docker-security-opt`); no runner is privileged.
- Give each runner only the storage it reaches in the table, by its mounts.
  Tags are not access control: whoever edits the CI configuration can pick any tag.
- `faire-runner` syncs and verifies the streams too, so it can reach sensitive data: host it
  like `sensitive-runner`.
- The stores are not enabled by clones (`autoenable=false`), so a host that does not reach
  one neither fails nor waits for an ssh password. Each runner sets `FAIRE_ENABLE_REMOTES` to
  the stores of its role: `collection-* accepted-*` for `sensitive-runner` and
  `faire-runner`, `collection-site-* accepted-site-*` (the open store) for `preproc-runner`,
  none for `git-only-runner` and `cache-runner`. A listed store that cannot be enabled fails
  the job. To give one rule or check another list, set `faire-remotes` in its entry. A
  CI/CD variable of the same name should take precedence over the runner's value (GitLab's
  variable precedence; not checked on a live instance).
- Every runner receives `FAIRE_GITLAB_TOKEN`, which can push to protected branches and so
  reach any CI variable: trust every runner you register.

Storage secrets (`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`) are CI/CD variables of the
platform, not of the host: `faire runners` neither asks for nor writes them. Mask them and
limit them to protected branches, so that only pipelines of protected branches receive them.

### Setting up a host

`faire runners` renders the deployment of one host and creates its runners in the group, with
an Owner token of the group (`create_runner` scope; see
[faire with GitLab](https://neurofedr8.github.io/faire/gitlab/)):

```sh
export FAIRE_GITLAB_TOKEN=<group access token>
faire runners https://github.com/neurofedr8/faire-bids.git /srv/faire-runners \
    --platform gitlab --platform-url https://gitlab.example.org --group <root group>
cd /srv/faire-runners && docker compose up -d
```

It asks which roles the host serves, its name, and the paths of the stores. The directory holds `compose.yml`, `config.toml` with the tokens,
`runners.yml` and your answers. Run the command again to change them: it overwrites the
rendered files and keeps the tokens.

It also renders `config.apptainer.toml`, the same runners as a custom executor that runs each
job in Apptainer, through Slurm (`apptainer_slurm`) or not (`git-only-runner`, `faire-runner` and `cache-runner`
always run on the host, as their jobs are light or I/O-bound; their `limit` keeps the login node light); its scripts are those of
`gitlab-ci-custom-executor-slurm-enroot_apptainer`, expected in `/opt/apptainer-runner/src`; `apptainer_workdir` holds its cache and workspace. Use one of the two
files as `config.toml` of the runner: Docker with `compose.yml`, or the custom executor, started
by your own `gitlab-runner run --config config.apptainer.toml`.

| Tag | Protected | Executor | Mounts |
|---|---|---|---|
| `sensitive-runner` | yes | Apptainer | sensitive and open stores |
| `preproc-runner` | yes | Apptainer | open store |
| `cache-runner` | yes | one job at a time | cache store, read-write |
| `faire-runner` | yes | plain | both stores (it verifies streams) |
| `git-only-runner` | no | Apptainer | none |

The rules of the preprocessing datasets set a job timeout (`faire-timeout`): 16 h for sMRIPrep,
36 h for fMRIPrep, 48 h for QSIPrep, 24 h for QSIRecon, 6 h for MRIQC. A job ends at the
`maximum_timeout` of its runner at the latest, which `preproc-runner` sets to 72 h in
`runners.yml`; change both when your data needs longer.

They also set `faire-sbatch`, the Slurm resources (CPUs, memory) of the job, as do the
conversion rules of the bids dataset (1–4 CPUs, 2–8 GB): with the Slurm
Apptainer executor (`apptainer_slurm`) faire passes it as the `COMMAND_OPTIONS_SBATCH` CI
variable, adds `-t` from `faire-timeout` and sets `JOB_TIME_SEC`. The values are starting
points (8–16 CPUs, 16–64 GB); tune them to your cluster and data. Add `--partition` or
`--account` there. With `--platform`, `faire runners` also creates the group-level `COMMAND_OPTIONS_SBATCH` that the jobs without the key use, set to
the `apptainer_sbatch_default` answer (add `--partition` or `--account` there too); it never overwrites a value the group already has, and reports when it differs.

Every runner but `git-only-runner` mounts the cache store read-only. A protected runner takes
jobs of protected branches and tags only; `git-only-runner` is not, or the pipelines of
unprotected branches would stay stuck.

- A job without seccomp and AppArmor confinement is weakly isolated from its host: give
  `sensitive-runner` a host of its own.
- Whoever reads `config.toml` or reaches the Docker socket controls the host: keep the directory
  out of git and readable by its owner.
- The cache job fills the cache of its own host; other hosts download as without a cache.
- Without Owner access, create the runners by hand and give each token in
  `FAIRE_RUNNER_TOKEN_<ROLE>`, e.g. `FAIRE_RUNNER_TOKEN_PREPROC_RUNNER`.

## Storage

Two RIA stores keep undefaced images away from the runners that process derivatives. Their
`wanted` expressions are opposites, on git-annex's `distribution-restrictions` tag: the
conversion sets it on anatomical images, the defacing removes it from those it defaced. The
conversion also tags each session's `scans.tsv`; the `anonymize` rule rewrites its acquisition
dates relative to the participant's first scan (`1800-01-01`, a session acquired earlier
getting earlier dates), then removes the tag from the new content. The file with the real dates
stays in the sensitive store.

| Dataset | Sensitive store | Local storage |
|---|---|---|
| streams | everything | - |
| raw BIDS | tagged content | untagged content |
| derivatives | - | everything |

| Runner | Sensitive store | Local storage |
|---|---|---|
| `sensitive-runner` | yes | yes |
| `faire-runner` | yes | yes |
| `preproc-runner` | no | yes |
| `git-only-runner` | no | no |

A study created with a single store keeps its undefaced images there: nothing moves them.

## CI/CD variables

Set on the root group, under *Settings > CI/CD > Variables*.

| Variable | Needed | Value |
|---|---|---|
| `FAIRE_GITLAB_TOKEN` | always | the access token, masked |
| `FAIRE_IMAGE` | always | `ghcr.io/neurofedr8/faire-bids:latest` |
| `FS_LICENSE` | fmriprep, smriprep, qsiprep, qsirecon, aslprep, nibabies | variable of type **File** holding the [FreeSurfer license](https://surfer.nmr.mgh.harvard.edu/registration.html) |
| `MIEEG2BIDS_DAYSBACK` | ephys stream | days `mieeg2bids --anonymize` shifts recording dates back by; **masked and protected** (GitLab masks only values of 8 characters or more) |
| `HF_TOKEN` | Hugging Face release | token with write access to the organisation |
| `FAIRE_GIT_RUNNER` | optional | overrides `git-only-runner`; empty leaves the jobs untagged |
| `FAIRE_DATA_RUNNER` | optional | overrides `faire-runner`; empty leaves the jobs untagged |
| `FAIRE_CACHE_RUNNER` | optional | tag of the runner filling the local collection cache (`cache-runner`); unset, no cache job runs, so set it only when a host serves that role |
| `FAIRE_CACHE` | schedule only | `1` in a pipeline schedule on the superdataset's `dev`: the pipeline runs only the cache fill, to refill the cache regularly (see [faire with GitLab](https://neurofedr8.github.io/faire/gitlab/)) |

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
