"""Load the YAML registries (data sources, datasets, business categories) into the database."""

import psycopg
import yaml

from creiq.config import get_settings


def load_sources() -> list[dict]:
    path = get_settings().registry_dir / "sources.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))["sources"]


def load_categories() -> list[dict]:
    path = get_settings().registry_dir / "business_categories.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))["categories"]


def sync_registry(conn: psycopg.Connection) -> dict[str, int]:
    sources = load_sources()
    n_datasets = 0
    for src in sources:
        source_id = conn.execute(
            """
            INSERT INTO meta.data_source
                (source_key, name, publisher, homepage_url, access_class, license_name, license_url,
                 license_restrictions, license_verified, notes)
            VALUES (%(source_key)s, %(name)s, %(publisher)s, %(homepage_url)s, %(access_class)s,
                    %(license_name)s, %(license_url)s, %(license_restrictions)s, %(license_verified)s,
                    %(notes)s)
            ON CONFLICT (source_key) DO UPDATE SET
                name = EXCLUDED.name, publisher = EXCLUDED.publisher, homepage_url = EXCLUDED.homepage_url,
                access_class = EXCLUDED.access_class, license_name = EXCLUDED.license_name,
                license_url = EXCLUDED.license_url, license_restrictions = EXCLUDED.license_restrictions,
                license_verified = EXCLUDED.license_verified, notes = EXCLUDED.notes, updated_at = now()
            RETURNING data_source_id
            """,
            {"notes": None, **src},
        ).fetchone()["data_source_id"]
        for ds in src["datasets"]:
            conn.execute(
                """
                INSERT INTO meta.dataset
                    (dataset_key, data_source_id, name, description, target_table, update_frequency,
                     integration_status)
                VALUES (%(dataset_key)s, %(source_id)s, %(name)s, %(description)s, %(target_table)s,
                        %(update_frequency)s, %(status)s)
                ON CONFLICT (dataset_key) DO UPDATE SET
                    data_source_id = EXCLUDED.data_source_id, name = EXCLUDED.name,
                    description = EXCLUDED.description, target_table = EXCLUDED.target_table,
                    update_frequency = EXCLUDED.update_frequency,
                    integration_status = EXCLUDED.integration_status, updated_at = now()
                """,
                {"description": None, "target_table": None, **ds, "source_id": source_id},
            )
            n_datasets += 1

    n_categories = 0
    for i, parent in enumerate(load_categories()):
        _upsert_category(conn, parent["key"], parent["name"], None, i * 100)
        n_categories += 1
        for j, child in enumerate(parent["children"]):
            _upsert_category(conn, child["key"], child["name"], parent["key"], i * 100 + j + 1)
            n_categories += 1
    conn.commit()
    return {"sources": len(sources), "datasets": n_datasets, "categories": n_categories}


def _upsert_category(conn, key: str, name: str, parent: str | None, sort_order: int) -> None:
    conn.execute(
        """
        INSERT INTO business.category (category_key, name, parent_key, sort_order)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (category_key) DO UPDATE SET
            name = EXCLUDED.name, parent_key = EXCLUDED.parent_key, sort_order = EXCLUDED.sort_order
        """,
        (key, name, parent, sort_order),
    )


def render_markdown() -> str:
    """docs/04-data-source-registry.md, generated so the document cannot drift from the registry."""
    out = [
        "# 04. Data Source & Integration Registry",
        "",
        "Generated from `data/registry/sources.yaml` by `creiq-ingest registry-doc`. Edit the YAML, not",
        "this file. Vintage, effective date, ingestion date, coverage and row counts of what is actually",
        "loaded are recorded per run in `meta.ingestion_run` and shown at `/data` and `GET /api/v1/datasets`.",
        "",
        "- **Access class**: public, licensed (third-party contract) or proprietary (CREIQ-derived).",
        "- **License verified**: yes only when the license is set by statute or shipped with the data.",
        "  Unverified data is for internal analysis and must not be redistributed.",
        "- **Status**: integrated (an ingestion job exists) or planned (researched, no job, no data).",
        "",
        "| Source | Publisher | Access | License | Verified |",
        "| --- | --- | --- | --- | --- |",
    ]
    sources = load_sources()
    for src in sources:
        out.append(
            f"| [{src['name']}](#{src['source_key']}) | {src['publisher']} | {src['access_class']} "
            f"| {src['license_name']} | {'yes' if src['license_verified'] else 'no'} |"
        )
    for src in sources:
        out += ["", f"## {src['source_key']}", "", f"**{src['name']}**, {src['publisher']}."]
        if src.get("homepage_url"):
            out.append(f"<{src['homepage_url']}>")
        out += ["", f"License: {src['license_name']}. {' '.join(src['license_restrictions'].split())}"]
        if src.get("notes"):
            out += ["", " ".join(src["notes"].split())]
        out += [
            "",
            "| Dataset | Key | Target table | Updates | Status | Quality notes |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
        for ds in src["datasets"]:
            notes = " ".join((ds.get("quality_notes") or ds.get("description") or "").split())
            out.append(
                f"| {ds['name']} | `{ds['dataset_key']}` | {ds.get('target_table') or '-'} "
                f"| {ds.get('update_frequency') or '-'} | {ds['status']} | {notes} |"
            )
    return "\n".join(out) + "\n"
