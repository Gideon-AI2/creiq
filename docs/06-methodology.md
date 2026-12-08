# 06. Analytical Methodology & Formula Library

Implemented formulas live in `backend/creiq/analytics/`. Every output of a formula marked
**estimate** is labelled as an estimate in the API (`is_estimate`) and the interface.

## Trade area

### TA-1 Areal weight (estimate)
For trade area \(T\) and block group \(b\):

\[ w_b = \frac{\operatorname{area}(b \cap T)}{\operatorname{area}(b)} , \qquad w_b = 1 \text{ if } b \subseteq T \]

Areas are geodesic (PostGIS `geography`). Total area is used, not land area.

*Assumption*: people, households and jobs are spread evenly across each block group. This is wrong
where a block group contains water, parks or industrial land, and the error grows as the trade
area gets smaller relative to block groups.

### TA-2 Apportioned count (estimate)
For a count variable \(x\) (aggregation `sum`): \( \hat{X}_T = \sum_b w_b \, x_b \).
Suppressed values are skipped. Published medians are never apportioned or averaged.

### TA-3 Margin of error
\( \mathrm{MOE}(\hat{X}_T) = \sqrt{\sum_b (w_b \, \mathrm{MOE}_b)^2} \), the Census Bureau's
approximation for a sum of estimates, at the ACS 90% level.

*Limitations*: assumes independent block-group errors and excludes the apportionment error of
TA-1, so it understates true uncertainty. LODES publishes no margin of error, so job estimates
have none.

### TA-4 Derived ratios (estimate)
| Metric | Formula |
| --- | --- |
| Mean household income | aggregate household income / households |
| Owner-occupied share | owner-occupied / (owner-occupied + renter-occupied) |
| Bachelor's or higher | (bachelor's + master's + professional + doctorate) / population 25+ |
| Unemployment rate | unemployed / civilian labor force |
| Jobs per resident | jobs located in area / population |

A ratio is null when an input is missing or the denominator is zero. No margin of error is
computed for ratios yet.

### TA-5 Interpolated median household income (estimate)
The 16 ACS B19001 income bins are apportioned with TA-2. With total \(N\), the median bin is the
first whose cumulative count reaches \(N/2\); with lower edge \(L\), upper edge \(U\), count \(n\)
and cumulative count below \(C\):

\[ \text{median} = L + \frac{N/2 - C}{n} (U - L) \]

Null when the median falls in the open-ended top bin ($200,000 or more).

*Assumption*: incomes are uniform within a bin. Census uses Pareto interpolation for wide bins, so
results differ slightly from published medians.

### TA-6 Confidence level
With coverage \(c\) = share of the trade area covered by loaded block groups, and \(p\) = share of
estimated population coming from partially included block groups:

| Level | Rule |
| --- | --- |
| low | \(c < 0.9\), or no population |
| high | \(c \ge 0.99\) and \(p \le 0.25\) |
| medium | \(p \le 0.6\) |
| low | otherwise |

The thresholds are judgment, not calibrated. Calibration against block-level decennial counts is
on the roadmap.

### Validation (Baltimore City, ACS 2020-2024)
| Check | CREIQ | Published | Difference |
| --- | --- | --- | --- |
| County population, apportioned from 618 block groups | 573,243 | 573,243 | 0 |
| County median household income, TA-5 | $62,112 | $62,177 | -0.1% |
| County jobs, apportioned (LODES 2024) | 349,882 | 349,882 (sum of blocks) | 0 |

These confirm the arithmetic and the loaders on an area where apportionment is trivial. They do
not validate small trade areas.

## Retail

### RI-1 Category classification
An OSM feature is classified by the first matching rule in `data/registry/business_categories.yaml`:
exact `key=value` rules first, then `key=*` wildcards, over the keys `shop`, `amenity`, `leisure`,
`tourism`. Features tagged `shop=vacant`, `shop=no` or `shop=yes` are excluded. Buildings are
reduced to the mean of their node coordinates.

*Limitations*: OSM is volunteer-maintained. Coverage varies by neighborhood and category, and
closures lag. Counts are lower bounds and must not be read as complete inventories.

## Property

### PI-1 Zoning of a parcel
The zoning districts that contain the parcel centroid. A parcel split by a district line reports
only the district at its centroid.

### Dataset coverage of a trade area
Establishments and parcels are loaded per county. For each, coverage is the share of the trade
area lying in counties with a current load. At zero coverage no counts are returned (unknown, not
zero); at partial coverage counts describe the covered part only and the interface says so. A
sample load (`--parcel-limit`) or a load whose county boundary is missing has unknown coverage:
counts are returned with a warning that they may be incomplete.

### Parcel summary in a trade area
Parcels whose centroid is inside the area. Total assessed value is the sum of land and improvement
assessments and is not market value.

## Sales and permits (CoDeMap)

CoDeMap's sales-history and permit tables are linked to Baltimore assessor parcels by block-lot.
The loader removes whitespace and uppercases block-lot values to match the parcel PIN. Sale rows
use `(blocklot, salenum)` as their source record key; permits use the unique, non-null case number.
History is retained even when its parcel is no longer mapped, but parcel detail and market activity
only include records that match a currently loaded parcel.

CoDeMap apportions multi-parcel deed prices across their parcel rows. In an audit of 549 recent
multi-parcel deeds, 446 had a parcel-layer `last_sale_price` equal to the CoDeMap deed price times
the parcel count. Trade-area activity therefore groups in-area parcel rows by deed liber, folio and
date before calculating arms-length deed count, median deed price and volume. `parcel_transfers`
remains the count of parcel rows. The spatial filter is applied before deed grouping, so a deed that
straddles the trade-area boundary contributes only the shares belonging to its in-area parcels.

Parcel detail shows up to ten most recent sales and permits. Trade-area market activity uses records
from the trailing 36 months, with parcel centroids covered by the trade area. The displayed window
start is the current date minus 36 months. Arms-length status is true when `HOW_CONVEYED` starts
with `ARMS LENGTH`; arms-length counts, median price and dollar volume exclude deeds with no priced
parcel rows. A source price of zero means no consideration and is treated as missing.

Permit counts include every matching permit, but declared-cost totals exclude costs greater than or
equal to $1,000,000,000 as likely entry errors. Raw values remain unchanged and parcel detail marks
those records with `cost_implausible`.

Repeated rows for one deed and parcel use the row with the highest sale number for deed aggregation.
Placeholder deed references (`deed_liber` ending in `99999` or `deed_folio` `9999`) remain separate sales, and parcel detail keeps only the highest sale-number row per real deed and parcel.
Market activity excludes future-dated sales and permits, and parcel detail sorts future-dated history after dated records.

The database stores deed grantee and grantor names, but the API never serves them. CoDeMap publishes
no license or terms of use; license status is unverified and raw records must not be redistributed.

## Designated areas and community associations

Maryland incentive-area layers are loaded statewide with only their specified attributes retained.
The Baltimore City county GEOID is assigned only when a source county field identifies Baltimore
City. CHAP districts use `OBJECTID` as the source key and are attributed to City of Baltimore CHAP
under CC BY 3.0. Invalid polygon geometry is repaired and reduced to multipolygons before storage.

The Community Association Directory is exported through its WebForms postback. Its stable source
identifier is the MD5 of the uppercased, trimmed organization name and address plus the trimmed ZIP.
Only organization fields are retained; contact details are excluded. Association matching is a
best-effort text match on the parcel's neighborhood name against association names or boundary
descriptions. The source does not state a license, so its use is internal-only pending confirmation.

## County economy (BLS)

QCEW ingestion walks backward from the current quarter and stores the eight latest available county
files; a 404 means that quarter has not been published. County totals use ownership code `0` and
industry `10`; the private-industry table uses ownership code `5` and aggregation level `74`, with
industry titles from the BLS titles file. LAUS stores the latest 24 available months for the four
county unemployment, employment and labor-force series. A `P` footnote marks a preliminary value.

## Planned (not implemented)
| Id | Formula | Needs |
| --- | --- | --- |
| CS-1 | Spending = sum over income bins of households times CEX mean spend | `cex_tables` |
| RV-1 | Void = expected minus observed establishments per category | CS-1, benchmark markets |
| SS-1 | Site score = weighted sum of normalized, visible components | Modules 2, 3, 6, 9 |
| TA-7 | Drive-time trade areas | Routing engine |
| TA-8 | Population-weighted apportionment using census blocks | Decennial block counts |
