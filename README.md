# skytruth-30x30

SkyTruth 30x30 Tracker is a compelling online experience that builds momentum towards meeting global biodiversity targets by unlocking opportunities for protecting the marine environment and forging connections with the wider 30x30 community.

## Maintenance documentation

### Key Components

- *Next.js Client*: The client-side application is developed using Next.js, a React framework that facilitates server-side rendering and efficient client-side navigation.

- *Strapi Headless CMS*: The back-end application is implemented using Strapi, which provides a flexible content management system and exposes APIs for dynamic data retrieval.

- *Analysis Cloud Function*: On-the-fly analysis results are generated through a cloud function, which connects to a spatially enabled PostgreSQL database.

- *Data Pipelines*: Data pipelines are responsible for feeding structured data into the SQL database and layers into Mapbox.

External services:

- *Mapbox*: used for serving layers for the map

This repository contains all the code and documentation necessary to set up and deploy the project. It is organised in 5 main subdirectories, with accompanying documentation inside each.

| Subdirectory name        | Description                                                                                      | Documentation                               |
|--------------------------|--------------------------------------------------------------------------------------------------|---------------------------------------------|
| frontend                 | The Next.js client application                                                                   | [frontend][frontend]                        |
| cms                      | The Strapi CMS / API                                                                             | [cms]                                       |
| cloud_functions/analysis | The on-the-fly analysis cloud function                                                           | [cloud functions][cloud_functions_analysis] |
| data                     | The Python data importers and uploaders                                                          | [data]                                      |
| infrastructure           | The Terraform project & GH Actions workflow (provisioning & deployment to Google Cloud Platform) | [infrastructure]                            |

### Deployment and Infrastructure

The project is deployed on the Google Cloud Platform (GCP) using GitHub Actions for continuous integration and deployment. The infrastructure is provisioned and managed using Terraform scripts, ensuring consistent and reproducible deployments.

### Development

In General each of subdirectories listed above act as standalone services and can be developed in isolation. For detailed instructions on development in those services please see the linked README's for the given service. There are, however, a few exceptions to this which are outlined below.

#### Frontend Typescript Types

Type definitions and internal data fetching hooks are automatically generated via integrations with [Orval][orval] and [Strapi][strapi]. Please see the [frontend documentation][frontend_types] for how to manage this dependency when developing locally.

#### Development Hooks

This repo uses `husky` to manage development flow hooks. There are two hooks:

- `pre-commit` lints and type checks the frontend when files there are staged. When CMS schema files are staged, it first regenerates the frontend types from the API spec that Strapi writes locally, so start the CMS on your branch before committing a schema change. A failure in any of these blocks the commit. For other changes that affect the types, such as routes or a Strapi upgrade, run `yarn types` in `frontend` yourself. The hook also formats and lints `cloud_functions/data_processing` and `cb_api` when files there are staged, so run `poetry install` in a project before committing to it. Automatic fixes are added to the commit. Staged files in any of these directories can't also have unstaged changes, so `git add -p` won't work there.
- `post-merge` installs dependencies when a `yarn.lock` file has changed.

The hooks do not sync the Strapi CMS config. That is a manual step, described in the [strapi config sync docs][strapi_config_sync]. To set up a local CMS first, see the [developing strapi docs][strapi_config].

[cloud_functions_analysis]: cloud_functions/analysis/README.md
[cms]: cms/README.md
[data]: data/README.md
[frontend]: frontend/README.md
[frontend_types]: frontend/README.md#automatic-type-building
[infrastructure]: infrastructure/README.md
[orval]: https://orval.dev/overview
[strapi]: https://strapi.io/
[strapi_config_sync]: cms/README.md#config-sync-plugin-and-configuration-version-control
[strapi_config]: cms/README.md#local-config-setup
