from datetime import date

import pytest
import yaml

from creiq.config import get_settings
from creiq.ingest import acs, registry
from creiq.ingest.jurisdictions import baltimore_city
from creiq.ingest.osm import CategoryMatcher

REGISTRY_DIR = get_settings().registry_dir


def test_registry_sources_are_complete_and_honest():
    sources = registry.load_sources()
    dataset_keys = [d["dataset_key"] for s in sources for d in s["datasets"]]
    assert len(dataset_keys) == len(set(dataset_keys))
    for source in sources:
        assert source["access_class"] in {"public", "licensed", "proprietary"}
        assert source["license_name"] and source["license_restrictions"]
    mobility = next(s for s in sources if s["source_key"] == "mobility_vendor")
    assert mobility["access_class"] == "licensed"
    assert all(d["status"] == "planned" for d in mobility["datasets"])


def test_osm_category_rules_are_unambiguous_and_classify():
    matcher = CategoryMatcher()
    category, tag = matcher.classify({"shop": "supermarket", "name": "X"})
    assert tag == "shop=supermarket"
    parents = {c["key"] for p in registry.load_categories() for c in p["children"]}
    assert category in parents
    assert matcher.classify({"highway": "residential"}) is None


def test_slugify():
    assert baltimore_city.slugify("Fell's Point / Upper") == "fell-s-point-upper"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("01152020", date(2020, 1, 15)), ("", None), (None, None), ("00000000", None), ("13452020", None)],
)
def test_parse_sale_date(raw, expected):
    assert baltimore_city.parse_sale_date(raw) == expected


def test_acs_suppression_sentinels_become_none():
    assert acs._number("-666666666") is None
    assert acs._number("") is None
    assert acs._number("1234") == 1234


def test_acs_variables_have_unique_keys():
    keys = [v.key for v in acs.VARIABLES]
    assert len(keys) == len(set(keys))


def test_registry_yaml_parses():
    for name in ("sources.yaml", "business_categories.yaml"):
        assert yaml.safe_load((REGISTRY_DIR / name).read_text(encoding="utf-8"))


def test_registry_document_is_up_to_date():
    doc = REGISTRY_DIR.parent.parent / "docs" / "04-data-source-registry.md"
    if not doc.exists():
        pytest.skip("docs/ is not available in this environment")
    assert doc.read_text(encoding="utf-8") == registry.render_markdown()
