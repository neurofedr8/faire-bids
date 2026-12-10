# Bootstrap a DMP

`faire bootstrap` asks this repository's questions in the terminal, writes a first ma-DMP and
validates it:

```sh
faire bootstrap https://github.com/neurofedr8/faire-bids.git dmp.json
```

It never overwrites an existing file. `--vcs-ref` selects the template version (default: latest
tag; `v0.1.0` has no questionnaire, so pass `--vcs-ref main` until a newer tag exists).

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
| public release | none, Hugging Face or S3 |

`--data NAME=VALUE` and `--data-file answers.yml` answer in advance; `--defaults` asks nothing.

## After bootstrap

`dmp.json` is yours to edit; bootstrap does not update it. Replace any remaining `TODO` and
`example.org` value, then check it:

```sh
faire validate dmp.json
```
