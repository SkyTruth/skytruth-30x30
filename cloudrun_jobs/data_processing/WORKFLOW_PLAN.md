# Monthly Pipeline Workflow Plan

How the monthly run in `dispatch_publisher` maps onto Google Workflows. Static/one-off methods are out of scope; the files they produce are listed under [Prerequisites](#prerequisites).

## Fan-out

Siblings run as `parallel` branches. A step with several incoming arrows starts only after all of them finish. Dashed nodes (tilesets) only run in production: the workflow reads `{"environment": "production"}` from its execution argument and treats a missing argument as non-production. Thick arrows only run when the previous step writes `{"updates": true}` (see [Passing results to the workflow](#passing-results-to-the-workflow)).

```mermaid
flowchart LR
    publisher --> mpatlas[download_mpatlas]
    publisher --> pp_pas[download_protected_planet_pas]
    publisher --> ps[download_protected_seas]

    %% Protected Seas branch
    ps --> fish[generate_fishing_protection_table] --> fish_up[update_fishing_protection_stats]

    %% Protected Planet branch: mpatlas and pp_pas run in parallel; iho waits for both
    pp_pas --> gadm_mpa[generate_gadm_minus_pa] --> gadm_mpa_up[update_gadm_minus_pa]
    pp_pas --> terr_hab[generate_terrestrial_habitats_minus_pa] --> terr_hab_up[update_terrestrial_habitats_minus_pa]
    mpatlas --> join((both done))
    pp_pas --> join
    join --> iho[generate_iho_pa_intersections]

    iho --> level[generate_marine_protection_level_stats_table]
    level --> level_up[update_mpaa_protection_level_stats]
    level -.-> mpatlas_tiles[update_mpatlas_tileset]

    iho --> pas[generate_protected_areas_table]
    pas ==>|updates| pas_up[update_protected_areas]
    pas ==>|updates| marine_tiles[update_marine_protected_areas_tileset]
    pas ==>|updates| terr_tiles[update_terrestrial_protected_areas_tileset]

    iho --> biome[generate_terrestrial_biome_stats]
    biome --> hab[generate_habitat_protection_table] --> hab_up[update_habitat_protection_stats]

    iho --> loc_mpa[generate_location_minus_mpa] --> loc_mpa_up[update_location_minus_mpa]
    iho --> loc_fhp[generate_location_minus_fhp_mpa] --> loc_fhp_up[update_location_minus_fhp_mpa]

    iho --> pp[download_protected_planet]
    pp --> cov[generate_protection_coverage_stats_table] --> cov_up[update_protection_coverage_stats]

    iho --> buf[generate_buffered_iho_pa_intersections]
    buf --> mangroves[generate_mangroves_minus_pa] --> mangroves_up[update_mangroves_minus_pa]
    buf --> seamounts[generate_seamounts_minus_pa] --> seamounts_up[update_seamounts_minus_pa]
    buf --> cwc[generate_cold_water_corals_minus_pa] --> cwc_up[update_cold_water_corals_minus_pa]
    buf --> salt[generate_saltmarshes_minus_pa] --> salt_up[update_saltmarshes_minus_pa]
    buf --> seagrass[generate_seagrasses_minus_pa] --> seagrass_up[update_seagrasses_minus_pa]
    buf --> crc[generate_climate_resilient_corals_minus_pa] --> crc_up[update_climate_resilient_corals_minus_pa]

    classDef envOnly stroke-dasharray: 5 5
    class mpatlas_tiles,marine_tiles,terr_tiles envOnly
```

The only join is "both done": `generate_iho_pa_intersections` reads files from both downloads, while the gadm and terrestrial-habitats chains only need `download_protected_planet_pas` and start as soon as it finishes. Everything else is a tree.

A `parallel` block only finishes when every branch does, so this join uses a `shared` `mpatlas_status` flag instead:

- The `mpatlas` branch sets it to `done`, or to `failed` if `download_mpatlas` runs out of attempts.
- After `download_protected_planet_pas`, a nested `parallel` runs the gadm chain, the terrestrial-habitats chain, and an iho branch that checks the flag every 10 minutes. It runs `generate_iho_pa_intersections` on `done` and stops with an error on `failed`.

## Files passed between monthly steps

Only files a step reads from an upstream monthly step. `+tol` is the `_0.0001` suffix; `{Mon}` is the run month (e.g. `Dec2026`).

| Step | Reads (from) |
|---|---|
| download_protected_planet_pas | none |
| generate_iho_pa_intersections | `WDPA_MARINE_FILE_NAME`+tol (pp_pas), `MPATLAS_FILE_NAME` (mpatlas) |
| generate_buffered_iho_pa_intersections | `WDPA_MARINE_FILE_NAME`+tol, `WDPA_TERRESTRIAL_FILE_NAME`+tol (pp_pas) |
| generate_gadm_minus_pa, generate_terrestrial_habitats_minus_pa, generate_terrestrial_biome_stats | `WDPA_TERRESTRIAL_FILE_NAME`+tol (pp_pas) |
| generate_location_minus_mpa | `WDPA_MARINE_WITH_SEAS_FILE_NAME`+tol (iho) |
| generate_location_minus_fhp_mpa | `MPATLAS_WITH_SEAS_FILE_NAME` (iho) |
| generate_marine_protection_level_stats_table | `MPATLAS_COUNTRY_LEVEL_FILE_NAME`, `MPATLAS_GLOBAL_FILE_NAME` (mpatlas), `MPATLAS_SEA_PAIRS_FILE_NAME` {Mon} (iho) |
| generate_protected_areas_table | `WDPA_META_FILE_NAME` (pp_pas), `MPATLAS_META_FILE_NAME` (mpatlas), `WDPA_SEA_PAIRS_FILE_NAME`+tol {Mon}, `MPATLAS_SEA_PAIRS_FILE_NAME` {Mon} (iho) |
| generate_habitat_protection_table | `WDPA_MARINE_FILE_NAME`+tol, `WDPA_TERRESTRIAL_FILE_NAME`+tol (pp_pas), `PA_TERRESTRIAL_HABITATS_FILE_NAME` (biome) |
| generate_protection_coverage_stats_table | `WDPA_COUNTRY_LEVEL_FILE_NAME`, `WDPA_GLOBAL_LEVEL_FILE_NAME` (download_protected_planet), `WDPA_SEA_PAIRS_FILE_NAME`+tol {Mon} (iho) |
| generate_*_minus_pa (marine habitats) | `WDPA_WITH_BUFFERED_SEAS_FILE_NAME`+tol (buf) |
| generate_fishing_protection_table | `PROTECTED_SEAS_FILE_NAME`, `PROTECTED_SEAS_SITES_FILE_NAME` (ps) |
| update_*_stats | the matching `tables/*_{Mon}.csv` from its generate step |
| update_*_minus_pa | the matching `conservation_builder/` parquet or tiles from its generate step |
| update_protected_areas | `WDPA_PA_FILE_NAME` (pas) |
| tileset updates | `MPATLAS_FILE_NAME` / `WDPA_*_FILE_NAME`+tol; write to `PMTILES_BUCKET` |

## Prerequisites

Files the monthly run reads but doesn't produce. They must already exist in the bucket:

- `process_gadm`: GADM geoms
- `process_eezs`: EEZ and marine locations
- `process_eez_land_union`: GADM/EEZ union
- `process_near_shore_iho`: near-shore IHO and buffered marine locations
- `process_marine_habitat_geoms`: `static/{habitat}_by_location.parquet` and global habitat areas
- `process_mangrove_raster`: `static/mangroves.tif`
- `process_terrestrial_biomes`: processed biome raster
- `generate_terrestrial_biome_stats_country`: country terrestrial habitat stats
- `download_high_seas`: `static/high_seas.zip`
- Uploaded by hand: `raw/climate_resilient_corals.tif`, `processing/related_countries.json`, `processing/regions_with_territories.json`

## Notes for building the workflow

- **Month boundary.** `{Mon}` comes from `today_formatted`, evaluated separately in each job. `download_protected_planet_pas`, `download_mpatlas` and `download_protected_seas` can reschedule themselves over days, so a writer and reader can land in different months and miss each other's file. The workflow should set the run month once and pass it in every job's `RUN_PAYLOAD`.
- **Ordering is stricter than the data needs.** `generate_terrestrial_biome_stats` (and so `generate_habitat_protection_table`) reads nothing from iho and could follow `download_protected_planet_pas` directly. `download_protected_planet` reads nothing; only its child needs iho.
- <a id="passing-results-to-the-workflow"></a>**Passing results to the workflow.** A Cloud Run Job can't return a value to the workflow, so a job that decides what runs next writes a small JSON file to GCS, and the workflow reads it with the Cloud Storage connector (`googleapis.storage.v1.objects.get`, `alt: media`) and branches with a `switch`. The workflow's service account needs read access to those files.
  - `generate_protected_areas_table` writes `WDPA_PA_UPDATES_FILE_NAME` (`intermediates/pa_updates/updates.json`): `{"updates": true}` when the diff has new, changed or deleted PAs.
- **Self-rescheduling retries.** `ScheduleRetry` currently re-enqueues through Cloud Tasks. Under the workflow, these become `try`/`retry` with `sys.sleep`.
- **TODO (TECH-3777): split `generate_habitat_protection_table`.** It loops over marine habitats (mangroves, seamounts, cold-water-corals, saltmarshes, seagrasses, plus other-corals and climate-resilient-corals) and terrestrial biomes (forest, savanna, shrubland, grassland, wetlands-open-waters, rocky-mountains, desert, artificial). Splitting it into one step per habitat would let them run in parallel, with a join step that combines them into the table.
