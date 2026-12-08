# 03. Database Schema and Data Dictionary

PostgreSQL 16 with PostGIS 3.4 and `pg_trgm`. All geometry is EPSG:4326. The schema is defined in
`backend/migrations/versions/`; those migrations are authoritative.

```mermaid
erDiagram
  DATA_SOURCE ||--o{ DATASET : publishes
  DATASET ||--o{ INGESTION_RUN : "loaded by"
  DATASET ||--o{ VARIABLE : defines
  INGESTION_RUN ||--o{ GEOGRAPHY : loaded
  INGESTION_RUN ||--o{ OBSERVATION : loaded
  INGESTION_RUN ||--o{ ESTABLISHMENT : loaded
  INGESTION_RUN ||--o{ PARCEL : loaded
  INGESTION_RUN ||--o{ PARCEL_SALE : loaded
  INGESTION_RUN ||--o{ PERMIT : loaded
  INGESTION_RUN ||--o{ ZONING_DISTRICT : loaded
  PARCEL ||--o{ PARCEL_SALE : "matched by jurisdiction and source id"
  PARCEL ||--o{ PERMIT : "matched by jurisdiction and source id"
  GEOGRAPHY_TYPE ||--o{ GEOGRAPHY : classifies
  GEOGRAPHY ||--o{ OBSERVATION : has
  VARIABLE ||--o{ OBSERVATION : measures
  CATEGORY ||--o{ ESTABLISHMENT : classifies
  CATEGORY ||--o{ CATEGORY : parent
```

## meta: provenance

### meta.data_source
One row per publisher product. Loaded from `data/registry/sources.yaml`.

| Column | Meaning |
| --- | --- |
| `source_key` | Stable identifier, e.g. `census_acs5` |
| `access_class` | `public`, `licensed` or `proprietary` |
| `license_name`, `license_url`, `license_restrictions` | License and what it restricts |
| `license_verified` | True only when set by statute or a license shipped with the data |

### meta.dataset
One row per dataset within a source.

| Column | Meaning |
| --- | --- |
| `dataset_key` | Stable identifier, e.g. `baltimore_parcels` |
| `target_table` | Table the dataset loads into |
| `update_frequency` | Publisher cadence |
| `integration_status` | `integrated` (a job exists) or `planned` |
| `quality_status` | `unvalidated`, `provisional`, `validated`, `deprecated` |
| `quality_notes` | Known limitations |

### meta.ingestion_run
One row per load of a dataset for one coverage scope.

| Column | Meaning |
| --- | --- |
| `coverage_key` | Scope, e.g. `county:24510` |
| `geographic_coverage` | Human-readable coverage |
| `vintage` | Data vintage, e.g. `2020-2024` for ACS |
| `effective_date` | Date the source says the data is current as of, when it says |
| `source_url`, `parameters` | Exactly what was fetched |
| `status` | `running`, `succeeded`, `failed`; `error` holds the failure |
| `is_current` | The run that data rows of this dataset and scope belong to (unique per scope) |
| `row_count`, `started_at`, `finished_at` | Load size and timing; `finished_at` is the ingestion date |

`meta.dataset_status` is a view joining the three for the API and the data-sources page.

## geo: boundaries

### geo.geography
| Column | Meaning |
| --- | --- |
| `geography_type` | `county`, `zcta`, `neighborhood`, `tract`, `block_group` |
| `geoid` | Census GEOID, or `<county>-<type>-<slug>` for local areas |
| `county_geoid` | Containing county; null for types that cross counties (ZCTA) |
| `vintage` | Boundary vintage |
| `land_area_sqm`, `water_area_sqm` | From TIGER where published |
| `geom`, `centroid` | MultiPolygon and its centroid |

## demo: demographics and jobs

### demo.variable
| Column | Meaning |
| --- | --- |
| `variable_key` | e.g. `population_total` |
| `unit` | `count`, `usd`, `years` |
| `aggregation` | `sum`: counts that may be added and apportioned. `median`: valid only for the geography it was published for |
| `source_table`, `source_column`, `universe` | Origin in the source product |

### demo.observation
Primary key `(geography_id, variable_id, vintage)`.

| Column | Meaning |
| --- | --- |
| `estimate` | Published value; null when suppressed by the publisher |
| `moe` | 90% margin of error where published (ACS); null otherwise |

## business

### business.category
Two-level CREIQ taxonomy (`parent_key` null for the 12 groups). Not NAICS.

### business.establishment
| Column | Meaning |
| --- | --- |
| `source_key`, `source_record_id` | Origin, e.g. `osm` and `node/123` |
| `name`, `brand`, `brand_wikidata` | As tagged in the source |
| `category_key` | CREIQ category |
| `source_category` | Original classification, e.g. `shop=supermarket` |
| `address`, `postcode` | As tagged; often missing in OSM |
| `geom` | Point (centroid for buildings) |

## property

### property.parcel
Unique on `(jurisdiction_geoid, source_parcel_id)`.

| Column | Meaning |
| --- | --- |
| `source_parcel_id` | Assessor identifier (Baltimore `PIN`) |
| `address`, `zip_code`, `neighborhood_name` | Situs fields from the assessor |
| `use_group`, `zoning_code` | Assessor use group and zoning code |
| `year_built`, `structure_area_sqft`, `dwelling_units` | Improvement attributes; null when not positive |
| `assessed_land_value`, `assessed_improvement_value` | Current assessment, USD. Not market value |
| `last_sale_date`, `last_sale_price` | Most recent recorded transfer |
| `is_vacant_lot`, `is_vacant_building` | Source fields `NO_IMPRV = Y` and `VACIND = Y`. Meanings are read from the field names; the City data dictionary has not been checked |
| `lot_area_sqm` | Computed from geometry |

### property.zoning_district
Zoning polygons with `zone_code`, optional `overlay` and `reference_url`.

### property.parcel_sale
One CoDeMap deed transfer per source record. Unique on `(jurisdiction_geoid, source_record_id)`;
linked to parcels by `(jurisdiction_geoid, source_parcel_id)` without a foreign key so unmatched
history for retired parcels is retained.

| Column | Meaning |
| --- | --- |
| `source_parcel_id` | Normalized Baltimore block-lot / assessor PIN |
| `sale_number`, `deed_date`, `price` | Source sale number, deed date, and adjusted price; zero is stored as null |
| `conveyance_type`, `is_arms_length` | Source conveyance and flag derived from `HOW_CONVEYED` |
| `grantee`, `grantor` | Deed-party names stored in the database; never exposed by the API |
| `deed_liber`, `deed_folio` | Recorded deed reference |

### property.permit
One CoDeMap permit per case number. Unique on `(jurisdiction_geoid, source_record_id)`; linked to
parcels by `(jurisdiction_geoid, source_parcel_id)` without a foreign key.

| Column | Meaning |
| --- | --- |
| `source_parcel_id`, `case_number` | Normalized block-lot and unique CoDeMap case number |
| `case_type`, `permit_type`, `description` | Source permit classification and description |
| `declared_cost`, `issued_date`, `expiration_date` | Declared cost and source dates |
| `existing_use`, `proposed_use`, `reference_url` | Use codes and Accela record URL |

## Conventions

- Upserts keep surrogate ids stable across refreshes, so observations stay attached to geographies.
- A full refresh deletes rows of the same scope that the new run did not touch.
- Sampled loads (`--parcel-limit`) never delete.
