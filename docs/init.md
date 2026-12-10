# Initialize the study

With the [platform set up](setup.md) and a valid `dmp.json`:

```sh
export FAIRE_GITLAB_TOKEN=<token>
faire init dmp.json --platform gitlab --platform-url https://gitlab.example.org \
    --group lab/studyx --workdir ./studyx --dry-run
```

`--dry-run` reports what would change. Remove it to create the repositories.

Running `faire init` again after editing the plan reconciles the study with it; changes it
cannot apply are reported.

## Next

!!! note "TODO"
    Index the first pilot session (`faire index`), review the protocol compliance
    configuration, process a first session.
