# 01. Master Product Requirements

## Purpose

CREIQ turns fragmented geographic, demographic, retail and property information into market
intelligence for retail real estate, commercial property analysis, site selection, market research
and investment decisions. It is a proprietary platform with its own data store, models and methods,
not a front end over third-party dashboards.

## Users

| User | Decision supported |
| --- | --- |
| Retail broker / tenant rep | Which sites fit a tenant's customer and competition profile |
| Developer / investor | Whether a property or submarket justifies acquisition or repositioning |
| Retailer real-estate team | Where to open, relocate or close |
| Economic development staff | Which categories are missing from a corridor and why |

## Geographic rollout

1. Baltimore City (current).
2. Baltimore County.
3. Greater Baltimore metro.
4. Washington-Baltimore region (DMV).
5. Nationwide.

National sources (Census, LODES, OSM) are loaded per county by one command. Local sources (parcels,
zoning, neighborhoods) need one loader per jurisdiction under `backend/creiq/ingest/jurisdictions/`.

## Modules

Status: **built** (usable today), **partial** (data present, analysis incomplete), **planned**,
**blocked** (needs a licensed source).

| # | Module | Status | Notes |
| --- | --- | --- | --- |
| 1 | Market Overview | partial | Boundaries, choropleths, search. No market summary page yet |
| 2 | Trade Area Analysis | built | Radius, boundary, polygon (API). Drive-time planned |
| 3 | Retail Intelligence | partial | OSM establishments by category. No chain or sales data |
| 4 | Retail Void Analysis | planned | Needs demand model and benchmark ratios |
| 5 | Foot Traffic | blocked | No public source. Needs a mobility vendor |
| 6 | Demographic Intelligence | built | ACS 5-year with margins of error |
| 7 | Consumer Spending | planned | BLS CEX allocation model; estimates only |
| 8 | Competitive Intelligence | planned | Depends on 3 and 5 |
| 9 | Property Intelligence | partial | Parcels, assessment, sales, vacancy, zoning. No listings or leases |
| 10 | Market Analytics | planned | Trends need multiple vintages |
| 11 | Site Selection | planned | Scoring model on top of 2, 3, 6, 9 |
| 12 | Reporting / Saved Research | planned | Needs accounts |

Per-module inputs, methods and outputs are in `05-module-specifications.md`.

## Product principles

1. **No fabricated data.** A module without a real source shows nothing rather than a placeholder.
2. **Estimates are labelled.** Every modelled number carries its method, assumptions, margin of
   error where one exists, and a confidence level.
3. **Provenance everywhere.** Each record traces to an ingestion run with source, vintage,
   effective date, coverage and license.
4. **Access class is explicit.** Public, licensed and proprietary data are distinguished in the
   registry, the database and the interface.
5. **Foundation before features.** A module ships only after its data and method are validated.
6. **National from the start.** No Baltimore-specific assumption outside `jurisdictions/`.

## Non-functional requirements

| Area | Requirement | Today |
| --- | --- | --- |
| Performance | Trade-area summary under 2 s for a 5-mile radius | About 1.6 s for a 5-mile radius in central Baltimore on the development machine (one request); not load tested |
| Security | Authentication, role-based access, audit log | Not built; local development only |
| Availability | 99.9% once in production | Not deployed |
| Data freshness | Each dataset refreshed at its publisher's cadence | Manual command; scheduler planned |
| Accessibility | WCAG 2.1 AA for non-map controls | Labelled controls; not audited |

## Out of scope for the foundation

Accounts and billing, production deployment, licensed data purchases, mobile apps.
