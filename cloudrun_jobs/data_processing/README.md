# Data Processing

The purpose of these Cloud Run Jobs is to download, store, process, and update the database with current data related to protected areas. Each METHOD in `src/core/methods.json` has its own job, named `<project>-data-<method-with-hyphens>`. `methods.json`'s path is hardcoded in `.github/workflows/deploy-data-cloud-job.yml` and `infrastructure/base/modules/env/main.tf`, so moving it requires updating both. A monthly Cloud Scheduler starts the `publisher` job, and each step enqueues the next through Cloud Tasks.

## Architecture

For architecture, data sources and the high-level data update plan, please see the [internal documentation][documentation].

## National Targets

The marine and terrestrial conservation targets shown for each location come from a hand review of Convention on Biological Diversity reports, which produced the national targets CSV in the bucket. Targets the review was not confident in, and targets with no date to reach them by, are discarded. The global target is not a national commitment, so it is set from the Kunming-Montreal Global Biodiversity Framework.

## Development

This project is managed using [Poetry][poetry]. Install Poetry and then run `poetry install` from this directory to install dependencies.

### Environment Variables

There are several environment variables that need to be set for local development. These variables are all set by terraform in production, see the [infrastructure docs][infrastructure] for more information. The necessary env vars are defined in `.env.default`. Create a new file called `.env` adjacent to `.env.default` copy `.env.default` to `.env` and populate with the needed values. These values can be found in GCP secret manager.

Some helpful commands while developing:

* Linting: `poetry run ruff check --fix`
* Formatting: `poetry run ruff format`
* Testing: `poetry run pytest`

### Running a Method Locally

The job reads its payload from the `RUN_PAYLOAD` env var, runs that METHOD once, and exits. Run it natively:

```shell
(set -a; source .env; RUN_PAYLOAD='{"METHOD": "dry_run"}' poetry run python main.py)
```

or in docker - NOTE: you must have docker and docker-compose installed

```shell
RUN_PAYLOAD='{"METHOD": "dry_run"}' docker compose up --build
```

If writing to an actual GCP bucket you must be authorized locally to write to and read from the bucket in question.

### Seeding Protected Seas Sites

`seed_protected_seas_sites` is a one-time bootstrap for creating the Protected Seas sites dataset from local Navigator LFP GeoJSON exports. The directory must contain files with `LFP0` through `LFP5` in their names and a filename ending in `_MMDDYY.json`. From the `data_processing` directory, run:

```shell
poetry run python -c 'from src.methods.protected_seas import seed_protected_seas_sites; seed_protected_seas_sites("/path/to/navigator/exports")'
```

The function combines the exports, uploads a dated archive snapshot, and copies that snapshot to the current Protected Seas sites file. By default it uses the bucket and project configured by the local environment; they can also be supplied directly with the `bucket` and `project` arguments. Local GCP credentials must have permission to write to the target bucket.

Seeding can also be rerun from a newer full export to skip a large backlog of changes: the export date becomes the date the next monthly update syncs from.

### Protected Seas Monthly Sync

`download_protected_seas` calls `update_protected_seas_data`, which asks Navigator for sites changed since the dataset's `last_updated` date. Attributes (name, country, LFP, `wdpa_id`, `type`) come from the search results. Boundaries are fetched from Site Details, which Navigator rate limits to 5 calls per 10 seconds, only for new sites and sites whose `last_boundary_update` is newer than the stored one.

Boundary fetches stop after `PROTECTED_SEAS_FETCH_BUDGET_SECONDS` (see `params.py`), leaving time to save before the Cloud Run job timeout. If the budget runs out or some fetches fail, the progress is saved but `last_updated` stays at the previous sync date, and `download_protected_seas` schedules another run a minute later (up to the limit in `METHOD_RETRY_CONFIGS`, after which it sends a Slack alert). Each run continues where the last stopped, skipping boundaries already stored. `last_updated` only advances, to the date the run started, once a sync applies every change, and only then does the pipeline move on to the next step.

### Running Deployed Jobs

Each method can be run in CLI by executing its job with a payload:

```shell
gcloud run jobs execute dev-data-download-marine-habitats --region us-east1 \
  --update-env-vars '^@^RUN_PAYLOAD={"METHOD": "download_marine_habitats"}'
```

To continue onto the following steps, add `TRIGGER_NEXT`, the Cloud Tasks queue and the invoker service account to the payload, where `<project>` is `x30-dev` or `x30-prod`:

```shell
--update-env-vars '^@^RUN_PAYLOAD={"METHOD": "download_marine_habitats", "TRIGGER_NEXT": true, "QUEUE_NAME": "<project>-monthly-data-pipes-jobs", "INVOKER_SA": "<project>-data-tasks-invoker@<gcp-project-id>.iam.gserviceaccount.com"}'
```

The `^@^` prefix makes `@` the separator between env vars, so commas inside the JSON are kept.

There are scheduled monthly jobs to download MPATLAS, Protected Seas, and Protected Planet data. The habitat data and Marine Region data is more or less static and can be run with the above statement.

- #TODO: The Marine Region and habitat filenames are currently hardcoded in params.py and we should update this.

[documentation]: https://drive.google.com/drive/folders/1EkZvHqNViCg__OaCxpPrYIQoTj_YLJIo
[infrastructure]: ../../infrastructure/README.md
[poetry]: https://python-poetry.org/docs/
