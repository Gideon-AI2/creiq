# 05. Module Specifications

Each module lists inputs, sources, methodology, processing, outputs, visualizations, user
functionality and dependencies. Formula ids refer to `06-methodology.md`. "Today" states what is
implemented; everything else is the specification.

## 1. Market Overview
- **Inputs**: boundaries, demographic observations, establishments, parcels.
- **Sources**: `tiger_*`, `tigerweb_zcta`, `baltimore_neighborhoods`, `acs5_demographics`, `lodes_wac`.
- **Methodology**: published values per geography; no modelling.
- **Processing**: `GET /api/v1/geographies` joins the current observation of one variable.
- **Outputs**: boundary GeoJSON with value and margin of error; search results.
- **Visualizations**: quantile choropleth with legend and no-data class.
- **User functionality**: choose geography and variable, search, pan and zoom.
- **Dependencies**: none.
- **Today**: built, except a market summary page and time trends.

## 2. Trade Area Analysis
- **Inputs**: area of interest (radius, polygon, geography), block-group observations, points, parcels.
- **Sources**: `acs5_demographics`, `lodes_wac`, `osm_establishments`, `baltimore_parcels`.
- **Methodology**: TA-1 to TA-6.
- **Processing**: `POST /api/v1/trade-areas/summary`.
- **Outputs**: apportioned counts with margins of error, derived ratios, establishment counts by
  category, parcel summary, confidence level, sources.
- **Visualizations**: area outline on the map; results panel.
- **User functionality**: click for a radius (0.5, 1, 3, 5 mi), click a boundary, or search a place.
- **Dependencies**: module 6 data.
- **Today**: built. Drive-time areas and polygon drawing in the interface are planned. Drive-time
  needs a routing engine (OSRM or Valhalla on OSM) and is not approximated.

## 3. Retail Intelligence
- **Inputs**: establishments with category and brand.
- **Sources**: `osm_establishments`; planned: `baltimore_liquor_licenses`, a licensed POI vendor.
- **Methodology**: RI-1 classification by tag rule.
- **Processing**: `GET /api/v1/establishments`, `GET /api/v1/business-categories`.
- **Outputs**: points with category, brand, address and source tag; counts per category.
- **Visualizations**: category-coloured points, category filter.
- **User functionality**: filter by category group, click for details.
- **Dependencies**: none.
- **Today**: built on OSM only. OSM coverage is incomplete, so counts are lower bounds. No sales,
  square footage, opening dates or closures.

## 4. Retail Void Analysis
- **Inputs**: trade-area demand, establishments by category, benchmark supply ratios.
- **Sources**: modules 2, 3, 7; benchmark areas computed from CREIQ's own loaded markets.
- **Methodology**: RV-1 (planned): expected establishments per category from households and
  spending, compared with observed.
- **Outputs**: per-category gap with confidence. **Dependencies**: 2, 3, 7.
- **Today**: not built. Blocked on 7 and on establishment data complete enough to trust a gap.

## 5. Foot Traffic
- **Inputs**: visits, unique visitors, dwell time, visitor home locations per place.
- **Sources**: `mobility_visits` (licensed, vendor not selected).
- **Today**: not built and not approximated. No public dataset measures visits. LODES job counts
  and ACS population are shown as what they are, never as traffic.

## 6. Demographic Intelligence
- **Inputs**: ACS tables B01003, B01002, B11001, B25001, B25003, B19001, B19013, B19025, B15003,
  B23025, B25077, B25064; LODES WAC.
- **Sources**: `acs5_demographics`, `lodes_wac`.
- **Methodology**: published values; DM-1 for derived ratios.
- **Processing**: `GET /api/v1/geographies/{id}` returns observations with margins of error.
- **Outputs**: population, households, housing, income, education, labor force, home value, rent, jobs.
- **Today**: built for county, tract, block group, ZCTA. Age, race and ethnicity detail planned.

## 7. Consumer Spending
- **Inputs**: household counts by income bin; BLS CEX mean expenditure by income class.
- **Sources**: `acs5_demographics`, `cex_tables` (planned).
- **Methodology**: CS-1 (planned): households in each income bin times CEX mean spend for that
  income class. CEX is national or regional, so this is a model, not a local measurement.
- **Dependencies**: 6. **Today**: not built.

## 8. Competitive Intelligence
- **Inputs**: establishments, brands, visits. **Dependencies**: 3, 5.
- **Today**: not built. Brand counts and nearest-competitor distance can ship on OSM data;
  market share needs module 5.

## 9. Property Intelligence
- **Inputs**: parcels, assessments, sales, vacancy flags, zoning.
- **Sources**: `baltimore_parcels`, `baltimore_zoning`; planned: `md_parcels` for other counties.
- **Methodology**: source values as published; PI-1 zoning by parcel centroid.
- **Processing**: `GET /api/v1/parcels`, `GET /api/v1/parcels/{id}`.
- **Outputs**: parcel attributes, zoning, trade-area parcel summary.
- **Visualizations**: parcel polygons at zoom 15+, vacant parcels highlighted.
- **Today**: built for Baltimore City. Assessed value is not market value. No listings, leases,
  rents, ownership entities or permits; listing and lease data are licensed products.

## 10. Market Analytics
- **Inputs**: multiple vintages of 6 and 9. **Today**: not built; one vintage is loaded.
  ACS 5-year periods overlap, so only non-overlapping periods may be compared.

## 11. Site Selection
- **Inputs**: candidate sites, weighted criteria over 2, 3, 6, 9.
- **Methodology**: SS-1 (planned): transparent weighted score with each component shown.
- **Today**: not built.

## 12. Reporting and Saved Research
- **Inputs**: any module output, user identity. **Dependencies**: accounts.
- **Today**: not built. Reports must reproduce source, vintage and confidence labels.
