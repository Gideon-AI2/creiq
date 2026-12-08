"""`creiq-ingest`: data ingestion commands. Each command is idempotent and records an ingestion run."""

import json

import typer

from creiq.db import connect
from creiq.ingest import acs, bls_economy, community_associations, designated_areas, lodes, osm, tiger
from creiq.ingest.jurisdictions import baltimore_city, baltimore_dhcd
from creiq.ingest.registry import render_markdown, sync_registry

app = typer.Typer(no_args_is_help=True, add_completion=False)

County = typer.Option("24510", help="5-digit county GEOID (24510 = Baltimore City)")
Refresh = typer.Option(False, help="Re-download source files instead of using the cache")
# Latest vintages confirmed to exist at the publishers (see docs/04-data-source-registry.md).
DEFAULT_TIGER_YEAR = 2024
DEFAULT_ACS_YEAR = 2024
DEFAULT_LODES_YEAR = 2024


def _report(step: str, result: dict) -> None:
    typer.echo(f"{step}: {json.dumps(result, default=str)}")


@app.command("sync-registry")
def sync_registry_cmd() -> None:
    """Load data/registry/*.yaml into meta.data_source, meta.dataset and business.category."""
    with connect() as conn:
        _report("registry", sync_registry(conn))


@app.command("registry-doc")
def registry_doc_cmd() -> None:
    """Print docs/04-data-source-registry.md generated from the registry."""
    typer.echo(render_markdown(), nl=False)


@app.command("tiger")
def tiger_cmd(county: str = County, year: int = DEFAULT_TIGER_YEAR, refresh: bool = Refresh) -> None:
    """County, tract and block-group boundaries, then overlapping ZCTAs."""
    with connect() as conn:
        _report("tiger", tiger.ingest_tiger(conn, county, year, refresh=refresh))
        _report("zcta", tiger.ingest_zcta(conn, county))


@app.command("acs")
def acs_cmd(county: str = County, year: int = DEFAULT_ACS_YEAR, refresh: bool = Refresh) -> None:
    """ACS 5-year estimates (the 5-year period ending in --year)."""
    with connect() as conn:
        _report("acs", acs.ingest_acs(conn, county, year, refresh=refresh))


@app.command("lodes")
def lodes_cmd(county: str = County, year: int = DEFAULT_LODES_YEAR, refresh: bool = Refresh) -> None:
    """LODES workplace jobs aggregated to block groups."""
    with connect() as conn:
        _report("lodes", lodes.ingest_lodes(conn, county, year, refresh=refresh))


@app.command("osm")
def osm_cmd(county: str = County, refresh: bool = Refresh) -> None:
    """OpenStreetMap establishments."""
    with connect() as conn:
        _report("osm", osm.ingest_osm(conn, county, refresh=refresh))


@app.command("baltimore-neighborhoods")
def baltimore_neighborhoods_cmd() -> None:
    with connect() as conn:
        _report("neighborhoods", baltimore_city.ingest_neighborhoods(conn))


@app.command("baltimore-zoning")
def baltimore_zoning_cmd() -> None:
    with connect() as conn:
        _report("zoning", baltimore_city.ingest_zoning(conn))


@app.command("baltimore-parcels")
def baltimore_parcels_cmd(
    limit: int = typer.Option(None, help="Load only this many parcels (development sample)"),
) -> None:
    with connect() as conn:
        _report("parcels", baltimore_city.ingest_parcels(conn, limit=limit))


@app.command("baltimore-sales")
def baltimore_sales_cmd(
    limit: int = typer.Option(None, help="Load only this many records (development sample)"),
) -> None:
    """CoDeMap deed transfers by block-lot (about 0.9 million records; takes a while)."""
    with connect() as conn:
        _report("sales", baltimore_dhcd.ingest_sales(conn, limit=limit))


@app.command("baltimore-permits")
def baltimore_permits_cmd(
    limit: int = typer.Option(None, help="Load only this many records (development sample)"),
) -> None:
    """CoDeMap permits by block-lot (about 1.1 million records; takes a while)."""
    with connect() as conn:
        _report("permits", baltimore_dhcd.ingest_permits(conn, limit=limit))


@app.command("md-incentive-zones")
def md_incentive_zones_cmd() -> None:
    """Load Maryland Opportunity Zones, Enterprise Zones and other incentive areas."""
    with connect() as conn:
        _report("md-incentive-zones", designated_areas.ingest_md_incentive_zones(conn))


@app.command("baltimore-chap")
def baltimore_chap_cmd() -> None:
    """Load Baltimore City CHAP historic districts."""
    with connect() as conn:
        _report("chap", designated_areas.ingest_chap(conn))


@app.command("baltimore-associations")
def baltimore_associations_cmd() -> None:
    """Load Baltimore City community associations."""
    with connect() as conn:
        _report("associations", community_associations.ingest_associations(conn))


@app.command("bls-economy")
def bls_economy_cmd(county: str = County, refresh: bool = Refresh) -> None:
    """Load the latest available BLS QCEW and LAUS data for a county."""
    with connect() as conn:
        for dataset, result in bls_economy.ingest_economy(conn, county, refresh=refresh).items():
            _report(dataset, result)


@app.command("baltimore-city")
def baltimore_city_cmd(
    refresh: bool = Refresh,
    parcel_limit: int = typer.Option(None, help="Load only this many parcels (development sample)"),
) -> None:
    """Run every integrated job for Baltimore City in dependency order."""
    county = baltimore_city.COUNTY_GEOID
    with connect() as conn:
        _report("registry", sync_registry(conn))
        _report("tiger", tiger.ingest_tiger(conn, county, DEFAULT_TIGER_YEAR, refresh=refresh))
        _report("zcta", tiger.ingest_zcta(conn, county))
        _report("neighborhoods", baltimore_city.ingest_neighborhoods(conn))
        _report("acs", acs.ingest_acs(conn, county, DEFAULT_ACS_YEAR, refresh=refresh))
        _report("lodes", lodes.ingest_lodes(conn, county, DEFAULT_LODES_YEAR, refresh=refresh))
        _report("zoning", baltimore_city.ingest_zoning(conn))
        _report("osm", osm.ingest_osm(conn, county, refresh=refresh))
        _report("parcels", baltimore_city.ingest_parcels(conn, limit=parcel_limit))
        _report("sales", baltimore_dhcd.ingest_sales(conn, limit=parcel_limit))
        _report("permits", baltimore_dhcd.ingest_permits(conn, limit=parcel_limit))
        _report("md-incentive-zones", designated_areas.ingest_md_incentive_zones(conn))
        _report("chap", designated_areas.ingest_chap(conn))
        _report("associations", community_associations.ingest_associations(conn))
        for dataset, result in bls_economy.ingest_economy(conn, county, refresh=refresh).items():
            _report(dataset, result)
        conn.execute("ANALYZE")


if __name__ == "__main__":
    app()
