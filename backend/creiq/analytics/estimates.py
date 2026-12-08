"""Pure estimation formulas. Documented in docs/06-methodology.md; keep the two in step."""

import math

# Upper edge of each ACS B19001 household-income bin; None marks the open-ended top bin.
INCOME_BIN_EDGES: list[tuple[str, float, float | None]] = [
    ("hh_income_lt_10k", 0, 10_000),
    ("hh_income_10k_15k", 10_000, 15_000),
    ("hh_income_15k_20k", 15_000, 20_000),
    ("hh_income_20k_25k", 20_000, 25_000),
    ("hh_income_25k_30k", 25_000, 30_000),
    ("hh_income_30k_35k", 30_000, 35_000),
    ("hh_income_35k_40k", 35_000, 40_000),
    ("hh_income_40k_45k", 40_000, 45_000),
    ("hh_income_45k_50k", 45_000, 50_000),
    ("hh_income_50k_60k", 50_000, 60_000),
    ("hh_income_60k_75k", 60_000, 75_000),
    ("hh_income_75k_100k", 75_000, 100_000),
    ("hh_income_100k_125k", 100_000, 125_000),
    ("hh_income_125k_150k", 125_000, 150_000),
    ("hh_income_150k_200k", 150_000, 200_000),
    ("hh_income_200k_plus", 200_000, None),
]


def median_from_bins(counts: list[float], edges: list[tuple[float, float | None]]) -> float | None:
    """Median of a binned distribution by linear interpolation inside the median bin.

    Returns None when there are no households or the median falls in the open-ended top bin
    (it is then only known to be at least that bin's lower edge).
    """
    if len(counts) != len(edges):
        raise ValueError("counts and edges differ in length")
    total = sum(counts)
    if total <= 0:
        return None
    half = total / 2
    cumulative = 0.0
    for count, (lower, upper) in zip(counts, edges, strict=True):
        if cumulative + count >= half and count > 0:
            if upper is None:
                return None
            return lower + (half - cumulative) / count * (upper - lower)
        cumulative += count
    return None


def apportioned_moe(weighted_moes: list[float]) -> float | None:
    """90% margin of error of a sum of weighted estimates: root sum of squares (Census ACS guidance).

    Treats the component estimates as independent, and does not include the error introduced by
    areal apportionment itself, so it understates the true uncertainty of a trade-area estimate.
    """
    if not weighted_moes:
        return None
    return math.sqrt(sum(m * m for m in weighted_moes))


def ratio(numerator: float | None, denominator: float | None) -> float | None:
    if numerator is None or denominator is None or denominator <= 0:
        return None
    return numerator / denominator


def confidence_level(coverage_ratio: float, partial_weight_share: float, population: float | None) -> str:
    """Qualitative confidence in an apportioned trade-area estimate.

    coverage_ratio: share of the trade area covered by loaded block groups.
    partial_weight_share: share of the estimated population that comes from block groups only
        partly inside the trade area, i.e. the share that depends on the uniform-density assumption.
    """
    if coverage_ratio < 0.9 or population is None or population <= 0:
        return "low"
    if coverage_ratio >= 0.99 and partial_weight_share <= 0.25:
        return "high"
    if partial_weight_share <= 0.6:
        return "medium"
    return "low"
