# Bootstrap a DMP

`faire bootstrap` asks this repository's questions in the terminal, writes a first ma-DMP and
validates it:

```sh
faire bootstrap https://github.com/neurofedr8/faire-bids.git dmp.json
```

It never overwrites an existing file. `--vcs-ref` selects the template version (default: latest
tag; the questionnaire exists from `v0.2.0`).

## Questions

| Question | Answer |
|---|---|
| title, contact name, e-mail, ORCID | the study and its data steward |
| streams | MRI DICOMs, physiology, eye tracking, raw MRS, MEG/EEG/iEEG, behavior |
| instruments, per stream | `id@site, ...` |
| MRI data | anat, func, dwi |
| session sets | combinations of streams that one session may hold |
| derivatives | those the MRI data allow |
| local storage | `ria+file://` or `ria+ssh://` URL of the RIA store |
| sensitive storage | another RIA store, for the streams and undefaced images (see [setup](setup.md#storage)) |
| public release URL | empty for none, see below |
| Hugging Face resource group | asked for a Hugging Face release URL only; empty for none, see below |

`--data NAME=VALUE` and `--data-file answers.yml` answer in advance; `--defaults` asks nothing.

The public release URL holds `{dataset_id}`, replaced by each dataset's identifier (`bids`,
`fmriprep`, ..., `study`):

| URL | Release of `fmriprep` |
|---|---|
| `https://huggingface.co/datasets/org/mystudy.{dataset_id}` | repository `mystudy.fmriprep` |
| `s3://s3.amazonaws.com/bucket/mystudy/{dataset_id}` | AWS bucket `bucket`, prefix `mystudy/fmriprep/` |
| `s3://s3.example.org/mystudy.{dataset_id}` | bucket `mystudy.fmriprep` on `s3.example.org` |

In an `s3://` URL the host always comes first, also for AWS, unlike the AWS CLI. git-annex
creates a missing bucket if your credentials allow it; otherwise create the buckets first.

In a Hugging Face organisation with resource groups (Team & Enterprise plans), answer
`hf_resource_group` with the group's ID (24 hexadecimal characters, in the URL of the group's
page on the Hub) to have faire create the release repositories in that group instead of leaving
them visible to every member. If Hugging Face refuses the group, the release fails. Existing
repositories are not moved.

Answers are saved in `dmp.answers.yml` beside the plan, also after Ctrl-C: run the same command
again to resume or, once `dmp.json` is removed, to regenerate it.

## After bootstrap

`dmp.json` is yours to edit; bootstrap does not update it. Replace any remaining `TODO` and
`example.org` value, then check it:

```sh
faire validate dmp.json
```
