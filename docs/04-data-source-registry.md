# 04. Data Source & Integration Registry

Generated from `data/registry/sources.yaml` by `creiq-ingest registry-doc`. Edit the YAML, not
this file. Vintage, effective date, ingestion date, coverage and row counts of what is actually
loaded are recorded per run in `meta.ingestion_run` and shown at `/data` and `GET /api/v1/datasets`.

- **Access class**: public, licensed (third-party contract) or proprietary (CREIQ-derived).
- **License verified**: yes only when the license is set by statute or shipped with the data.
  Unverified data is for internal analysis and must not be redistributed.
- **Status**: integrated (an ingestion job exists) or planned (researched, no job, no data).

| Source | Publisher | Access | License | Verified |
| --- | --- | --- | --- | --- |
| [TIGER/Line Shapefiles](#census_tiger) | U.S. Census Bureau | public | U.S. Government work (public domain) | yes |
| [TIGERweb REST services](#census_tigerweb) | U.S. Census Bureau | public | U.S. Government work (public domain) | yes |
| [American Community Survey 5-year, table-based summary file](#census_acs5) | U.S. Census Bureau | public | U.S. Government work (public domain) | yes |
| [LEHD Origin-Destination Employment Statistics (LODES8)](#census_lodes) | U.S. Census Bureau, Center for Economic Studies | public | U.S. Government work (public domain) | yes |
| [Open Baltimore (City of Baltimore ArcGIS Online organisation)](#baltimore_open_data) | City of Baltimore | public | Not stated on the service items | no |
| [Baltimore City DHCD CoDeMap property services](#baltimore_dhcd) | City of Baltimore, Department of Housing & Community Development | public | Not stated on the service | no |
| [OpenStreetMap (Geofabrik regional extracts)](#osm) | OpenStreetMap contributors; extract by Geofabrik GmbH | public | Open Database License (ODbL) 1.0 | yes |
| [Maryland SDAT real property and CAMA data (MD iMAP)](#md_sdat) | Maryland Department of Planning / SDAT | public | Not yet reviewed | no |
| [Consumer Expenditure Surveys](#bls_cex) | U.S. Bureau of Labor Statistics | public | Not yet reviewed | no |
| [Device-location / visitation panel (vendor not selected)](#mobility_vendor) | To be selected | licensed | Commercial licence required | no |
| [CREIQ derived estimates](#creiq_models) | CREIQ | proprietary | Proprietary | yes |
| [Maryland incentive and historic areas (MD iMAP)](#md_imap_incentive_zones) | State of Maryland, MD iMAP | public | Provided as is | no |
| [CHAP historic districts](#baltimore_chap) | City of Baltimore CHAP | public | Creative Commons Attribution 3.0 (CC BY 3.0) | yes |
| [Baltimore City Community Association Directory](#baltimore_cad) | City of Baltimore | public | Not stated | no |
| [Quarterly Census of Employment and Wages and Local Area Unemployment Statistics](#bls) | U.S. Bureau of Labor Statistics | public | U.S. Government work (public domain) | yes |

## census_tiger

**TIGER/Line Shapefiles**, U.S. Census Bureau.
<https://www.census.gov/geographies/mapping-files/time-series/geo/tiger-line-file.html>

License: U.S. Government work (public domain). None on the data. Census asks for attribution and prohibits implying endorsement.

| Dataset | Key | Target table | Updates | Status | Quality notes |
| --- | --- | --- | --- | --- | --- |
| County boundaries | `tiger_county` | geo.geography | annual | integrated |  |
| Census tract boundaries | `tiger_tract` | geo.geography | annual | integrated |  |
| Census block group boundaries | `tiger_block_group` | geo.geography | annual | integrated |  |

## census_tigerweb

**TIGERweb REST services**, U.S. Census Bureau.
<https://tigerweb.geo.census.gov/tigerwebmain/TIGERweb_restmapservice.html>

License: U.S. Government work (public domain). None on the data.

| Dataset | Key | Target table | Updates | Status | Quality notes |
| --- | --- | --- | --- | --- | --- |
| 2020 ZIP Code Tabulation Areas | `tigerweb_zcta` | geo.geography | decennial | integrated | ZCTAs approximate USPS ZIP code delivery areas; they are not ZIP codes. |

## census_acs5

**American Community Survey 5-year, table-based summary file**, U.S. Census Bureau.
<https://www.census.gov/programs-surveys/acs/data/summary-file.html>

License: U.S. Government work (public domain). None on the data. Estimates are sample-based and carry margins of error.

The table-based summary file is used instead of api.census.gov because the API rejects requests without a key (observed 2026-12: HTTP 302 to missing_key.html). The summary file needs no key and is national, so the same job scales to nationwide coverage.

| Dataset | Key | Target table | Updates | Status | Quality notes |
| --- | --- | --- | --- | --- | --- |
| ACS 5-year demographic, income, housing and labour-force estimates | `acs5_demographics` | demo.observation | annual | integrated |  |

## census_lodes

**LEHD Origin-Destination Employment Statistics (LODES8)**, U.S. Census Bureau, Center for Economic Studies.
<https://lehd.ces.census.gov/data/>

License: U.S. Government work (public domain). None on the data. Block-level counts are synthetically noised for confidentiality, so small-area job counts are approximate.

| Dataset | Key | Target table | Updates | Status | Quality notes |
| --- | --- | --- | --- | --- | --- |
| Workplace Area Characteristics (jobs by workplace block) | `lodes_wac` | demo.observation | annual | integrated |  |
| Origin-Destination (home block to work block flows) | `lodes_od` | - | annual | planned |  |

## baltimore_open_data

**Open Baltimore (City of Baltimore ArcGIS Online organisation)**, City of Baltimore.
<https://data.baltimorecity.gov/>

License: Not stated on the service items. UNVERIFIED. The ArcGIS items for the layers below are public but carry no licence statement (licenseInfo is empty). Treat as internal-analysis-only until the City's terms are confirmed in writing; do not redistribute raw records.

| Dataset | Key | Target table | Updates | Status | Quality notes |
| --- | --- | --- | --- | --- | --- |
| Neighborhood Statistical Area (NSA) boundaries | `baltimore_neighborhoods` | geo.geography | irregular | integrated |  |
| Real Property Parcel Map | `baltimore_parcels` | property.parcel | irregular | integrated | Parcel polygons joined to the city real property file (assessment, use, sale). |
| Zoning districts | `baltimore_zoning` | property.zoning_district | irregular | integrated |  |
| Liquor licensed establishments | `baltimore_liquor_licenses` | - | irregular | planned |  |

## baltimore_dhcd

**Baltimore City DHCD CoDeMap property services**, City of Baltimore, Department of Housing & Community Development.
<https://codemap.baltimorecity.gov/>

License: Not stated on the service. UNVERIFIED. The CoDeMap ArcGIS services are public and need no login but publish no licence or terms of use. Treat as internal-analysis-only until the City's terms are confirmed in writing; do not redistribute raw records. Deed records name the parties to each transfer, who may be private individuals; those names are stored but not served by the API.

Tables behind CoDeMap's property popup. Records carry the City block-lot, which matches the parcel PIN once whitespace is removed. History exists for parcels that are no longer mapped.

| Dataset | Key | Target table | Updates | Status | Quality notes |
| --- | --- | --- | --- | --- | --- |
| Sales History (deed transfers by block-lot) | `baltimore_sales_history` | property.parcel_sale | irregular | integrated | One row per recorded deed with date, adjusted price and conveyance type. |
| Permits (building and trade permits by block-lot) | `baltimore_permits` | property.permit | irregular | integrated | Permit case, type, issue and expiry dates, declared cost and use codes. |

## osm

**OpenStreetMap (Geofabrik regional extracts)**, OpenStreetMap contributors; extract by Geofabrik GmbH.
<https://download.geofabrik.de/>

License: Open Database License (ODbL) 1.0. Attribution to OpenStreetMap contributors is required. Share-alike applies to derived databases that are publicly used; keep OSM-derived tables separable from licensed data.

Volunteer-maintained. Coverage of businesses is incomplete and uneven, and closures lag. It is a starting inventory, not a verified tenant roster.

| Dataset | Key | Target table | Updates | Status | Quality notes |
| --- | --- | --- | --- | --- | --- |
| Retail, food, service and other points of interest | `osm_establishments` | business.establishment | daily (extract) | integrated |  |

## md_sdat

**Maryland SDAT real property and CAMA data (MD iMAP)**, Maryland Department of Planning / SDAT.
<https://mdgeodata.md.gov/imap/rest/services/PlanningCadastre>

License: Not yet reviewed. UNVERIFIED. Needed for Baltimore County and statewide expansion.

| Dataset | Key | Target table | Updates | Status | Quality notes |
| --- | --- | --- | --- | --- | --- |
| Statewide parcel points and CAMA attributes | `md_parcels` | property.parcel | monthly | planned |  |

## bls_cex

**Consumer Expenditure Surveys**, U.S. Bureau of Labor Statistics.
<https://www.bls.gov/cex/>

License: Not yet reviewed. UNVERIFIED. National and regional tables only; no small-area detail.

Input to the planned consumer-spending model. Small-area spending will be a CREIQ estimate.

| Dataset | Key | Target table | Updates | Status | Quality notes |
| --- | --- | --- | --- | --- | --- |
| Expenditure by income class and region | `cex_tables` | - | annual | planned |  |

## mobility_vendor

**Device-location / visitation panel (vendor not selected)**, To be selected.

License: Commercial licence required. No public source provides visits, unique visitors, dwell time or visitor origins. The Foot Traffic module cannot produce results until a vendor is licensed. Nothing is ingested.

| Dataset | Key | Target table | Updates | Status | Quality notes |
| --- | --- | --- | --- | --- | --- |
| Place-level visits and visitor origins | `mobility_visits` | - | vendor-defined | planned |  |

## creiq_models

**CREIQ derived estimates**, CREIQ.

License: Proprietary. Derived from the sources above; inherits their restrictions.

| Dataset | Key | Target table | Updates | Status | Quality notes |
| --- | --- | --- | --- | --- | --- |
| Trade-area apportionment estimates (computed on request, not stored) | `creiq_trade_area_estimates` | - | on request | integrated |  |

## md_imap_incentive_zones

**Maryland incentive and historic areas (MD iMAP)**, State of Maryland, MD iMAP.
<https://mdgeodata.md.gov/imap/rest/services/BusinessEconomy/MD_IncentiveZones/FeatureServer>

License: Provided as is. Publicly accessible and provided as is. Attribute the source to State of Maryland, MD iMAP. License terms are unverified; internal analysis only until confirmed.

| Dataset | Key | Target table | Updates | Status | Quality notes |
| --- | --- | --- | --- | --- | --- |
| Opportunity Zone 2.0 | `md_opportunity_zone_2` | geo.designated_area | irregular | integrated |  |
| Opportunity Zone 1.0 | `md_opportunity_zone_1` | geo.designated_area | irregular | integrated |  |
| Enterprise Zone | `md_enterprise_zone` | geo.designated_area | irregular | integrated |  |
| Enterprise Zone Focus Area | `md_enterprise_zone_focus_area` | geo.designated_area | irregular | integrated |  |
| Sustainable Community | `md_sustainable_community` | geo.designated_area | irregular | integrated |  |
| BRNI area | `md_brni_area` | geo.designated_area | irregular | integrated |  |
| Arts & Entertainment District | `md_arts_entertainment_district` | geo.designated_area | irregular | integrated |  |

## baltimore_chap

**CHAP historic districts**, City of Baltimore CHAP.
<https://services1.arcgis.com/43Lm3JYE3nM91DAF/arcgis/rest/services/CHAP/FeatureServer/0>

License: Creative Commons Attribution 3.0 (CC BY 3.0). Attribute the source to City of Baltimore CHAP.

| Dataset | Key | Target table | Updates | Status | Quality notes |
| --- | --- | --- | --- | --- | --- |
| CHAP historic district | `baltimore_chap_historic_district` | geo.designated_area | irregular | integrated |  |

## baltimore_cad

**Baltimore City Community Association Directory**, City of Baltimore.
<https://cityservices.baltimorecity.gov/CAD/SearchAssociations.aspx>

License: Not stated. UNVERIFIED. No license is stated; internal-analysis-only until the City's terms are confirmed. Contact information is excluded from storage.

| Dataset | Key | Target table | Updates | Status | Quality notes |
| --- | --- | --- | --- | --- | --- |
| Community associations | `baltimore_community_associations` | civic.community_association | irregular | integrated |  |

## bls

**Quarterly Census of Employment and Wages and Local Area Unemployment Statistics**, U.S. Bureau of Labor Statistics.
<https://www.bls.gov/data/>

License: U.S. Government work (public domain). Public domain under 17 U.S.C. 105; attribution to the U.S. Bureau of Labor Statistics.

| Dataset | Key | Target table | Updates | Status | Quality notes |
| --- | --- | --- | --- | --- | --- |
| Quarterly Census of Employment and Wages | `bls_qcew` | econ.qcew | quarterly | integrated |  |
| QCEW industry titles | `bls_qcew_industry_titles` | econ.qcew_industry_title | irregular | integrated |  |
| Local Area Unemployment Statistics | `bls_laus` | econ.laus | monthly | integrated |  |
