"use client";

import { useEffect, useState } from "react";

import type { CountyEconomy, TradeAreaSummary } from "@/lib/api";
import { api } from "@/lib/api";
import { formatValue, METERS_PER_MILE, SQM_PER_SQMI } from "@/lib/format";

const HEADLINE = ["population_total", "households_total", "housing_units_total", "jobs_total"];

const DERIVED: { key: string; label: string; unit: string }[] = [
  { key: "median_household_income_interpolated", label: "Median household income (interpolated)", unit: "usd" },
  { key: "mean_household_income", label: "Mean household income", unit: "usd" },
  { key: "owner_occupied_share", label: "Owner-occupied share", unit: "percent" },
  { key: "bachelors_or_higher_share", label: "Bachelor's degree or higher (25+)", unit: "percent" },
  { key: "unemployment_rate", label: "Unemployment rate (civilian labor force)", unit: "percent" },
  { key: "jobs_per_resident", label: "Jobs per resident", unit: "ratio" },
];

const CONFIDENCE_TEXT = {
  high: "Nearly all of the estimate comes from block groups entirely inside the area.",
  medium: "A sizeable share comes from block groups only partly inside the area, split by land share.",
  low: "Most of the estimate depends on splitting block groups by land share, or data does not cover the area.",
};

const OPPORTUNITY_ZONE_PROGRAMS = new Set(["md_opportunity_zone_1", "md_opportunity_zone_2"]);

function title(summary: TradeAreaSummary): string {
  const d = summary.definition;
  if (d.type === "radius" && d.radius_m) return `${(d.radius_m / METERS_PER_MILE).toFixed(1)}-mile radius`;
  if (d.type === "geography") return d.name ?? "Selected area";
  return "Custom area";
}

export function TradeAreaPanel({ summary, onClose }: { summary: TradeAreaSummary; onClose: () => void }) {
  const [economy, setEconomy] = useState<CountyEconomy | null>(null);
  const byKey = new Map(summary.estimates.map((e) => [e.variable_key, e]));
  const { confidence, parcels, establishments } = summary;
  const { market_activity: marketActivity } = summary;
  const noData = summary.estimates.length === 0;
  const designationsByProgram = new Map<string, typeof summary.designations>();
  summary.designations.forEach((designation) => {
    const group = designationsByProgram.get(designation.program) ?? [];
    group.push(designation);
    designationsByProgram.set(designation.program, group);
  });
  const designationGroups = [...designationsByProgram.values()]
    .sort((a, b) => a[0].program_label.localeCompare(b[0].program_label));

  useEffect(() => {
    let stale = false;
    setEconomy(null);
    if (!summary.county_geoid) return () => {
      stale = true;
    };
    api.economy(summary.county_geoid)
      .then((data) => {
        if (!stale) setEconomy(data);
      })
      .catch(() => {
        if (!stale) setEconomy(null);
      });
    return () => {
      stale = true;
    };
  }, [summary.county_geoid]);

  return (
    <aside className="panel results" aria-label="Trade area results">
      <header>
        <div>
          <h2>{title(summary)}</h2>
          <p className="muted">{(summary.area.area_sqm / SQM_PER_SQMI).toFixed(2)} sq mi</p>
        </div>
        <button type="button" className="ghost" onClick={onClose} aria-label="Close results">
          Close
        </button>
      </header>

      <p className={`badge confidence-${confidence.level}`}>
        Estimate &middot; {confidence.level} confidence
      </p>
      <p className="note">
        {noData
          ? "No demographic data is loaded for this area."
          : `${CONFIDENCE_TEXT[confidence.level]} ${confidence.block_groups} block groups, ${confidence.block_groups_partial} partial.`}
      </p>

      {!noData && (
        <>
          <dl className="headline">
            {HEADLINE.map((key) => {
              const e = byKey.get(key);
              return (
                <div key={key}>
                  <dt>{e?.label ?? key}</dt>
                  <dd>{formatValue(e?.value, "count")}</dd>
                  <span className="muted">{e?.moe ? `± ${formatValue(e.moe, "count")}` : "no published MOE"}</span>
                </div>
              );
            })}
          </dl>
          <table>
            <tbody>
              {DERIVED.map((d) => (
                <tr key={d.key}>
                  <th scope="row">{d.label}</th>
                  <td>{formatValue(summary.derived[d.key], d.unit)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}

      <h3>Businesses{establishments.total !== null && ` (${formatValue(establishments.total, "count")})`}</h3>
      <CoverageNote ratio={establishments.coverage_ratio} what="Business data" />
      {establishments.total !== null && (
        <p className="note">Counted from OpenStreetMap. Volunteer-mapped, so counts are a lower bound.</p>
      )}
      <table>
        <tbody>
          {establishments.groups.map((g) => (
            <tr key={g.group_key}>
              <th scope="row">{g.name}</th>
              <td>{formatValue(g.establishments, "count")}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <h3>Parcels</h3>
      <CoverageNote ratio={parcels.coverage_ratio} what="Parcel data" />
      {parcels.summary && (
        <table>
          <tbody>
            <tr><th scope="row">Parcels</th><td>{formatValue(parcels.summary.parcels, "count")}</td></tr>
            <tr><th scope="row">Vacant lots</th><td>{formatValue(parcels.summary.vacant_lots, "count")}</td></tr>
            <tr>
              <th scope="row">Vacant buildings</th>
              <td>{formatValue(parcels.summary.vacant_buildings, "count")}</td>
            </tr>
            <tr>
              <th scope="row">Total assessed value</th>
              <td>{formatValue(parcels.summary.assessed_value_total, "usd")}</td>
            </tr>
            <tr><th scope="row">Median year built</th><td>{parcels.summary.median_year_built ?? "n/a"}</td></tr>
          </tbody>
        </table>
      )}
      {parcels.by_owner_type && parcels.by_owner_type.length > 0 && (
        <>
          <h4>Parcels by owner type</h4>
          <table className="parcel-owner-table">
            <thead>
              <tr>
                <th scope="col">Owner type</th>
                <th scope="col">Parcels</th>
                <th scope="col">Assessed value</th>
              </tr>
            </thead>
            <tbody>
              {parcels.by_owner_type.map((owner) => (
                <tr key={owner.owner_type}>
                  <th scope="row">{owner.owner_type === "llc"
                    ? "LLC"
                    : owner.owner_type[0].toUpperCase() + owner.owner_type.slice(1)}</th>
                  <td>{formatValue(owner.parcels, "count")}</td>
                  <td>{formatValue(owner.assessed_value, "usd")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}

      <h3>Designations</h3>
      {summary.designations.length === 0 ? (
        <p className="muted">No designated areas overlap this area.</p>
      ) : (
        <div className="designation-groups">
          {designationGroups.map((group) => {
            const [first] = group;
            if (OPPORTUNITY_ZONE_PROGRAMS.has(first.program)) {
              const share = group.reduce(
                (total, designation) => total + Number(designation.share_of_area),
                0,
              );
              return (
                <div className="designation-group" key={first.program}>
                  <h4>{first.program_label}</h4>
                  <p>
                    {group.length} {group.length === 1 ? "tract" : "tracts"}, {formatValue(share, "percent")} of area
                  </p>
                </div>
            );
            }
            return (
              <div className="designation-group" key={first.program}>
                <h4>{first.program_label}</h4>
                <ul>
                  {group.map((designation) => (
                    <li key={`${designation.program}-${designation.name}`}>
                      <span className="designation-name">{designation.name}</span>
                      <span className="designation-share">
                        {formatValue(designation.share_of_area, "percent")} of area
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            );
          })}
        </div>
      )}

      {economy && (
        <section className="economy-card">
          <h3>County economy ({economy.county_name}, BLS)</h3>
          {economy.qcew && (
            <>
              <p className="muted">QCEW {economy.qcew.year} Q{economy.qcew.qtr}</p>
              <table>
                <tbody>
                  <tr>
                    <th scope="row">Month 3 employment</th>
                    <td>{formatValue(economy.qcew.month3_emplvl, "count")}</td>
                  </tr>
                  <tr>
                    <th scope="row">Establishments</th>
                    <td>{formatValue(economy.qcew.establishments, "count")}</td>
                  </tr>
                  <tr>
                    <th scope="row">Average weekly wage</th>
                    <td>{formatValue(economy.qcew.avg_wkly_wage, "usd")}</td>
                  </tr>
                  <tr>
                    <th scope="row">Employment change, year over year</th>
                    <td>
                      {economy.qcew.oty_month3_emplvl_pct_chg === null
                        ? "n/a"
                        : formatValue(economy.qcew.oty_month3_emplvl_pct_chg / 100, "percent")}
                    </td>
                  </tr>
                </tbody>
              </table>
              <h4>Top private industries</h4>
              <table className="economy-industry-table">
                <thead>
                  <tr>
                    <th scope="col">Industry</th>
                    <th scope="col">Month-3 employment</th>
                  </tr>
                </thead>
                <tbody>
                  {economy.top_industries.map((industry) => {
                    const industryTitle = industry.title?.replace(/^NAICS\s+[\d-]+\s*/, "").trim();
                    return (
                      <tr key={industry.industry_code}>
                        <td>{industryTitle || industry.industry_code}</td>
                        <td>{formatValue(industry.month3_emplvl, "count")}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </>
          )}
          <h4>Unemployment rate (LAUS)</h4>
          <table>
            <thead><tr><th scope="col">Month</th><th scope="col">Rate</th></tr></thead>
            <tbody>
              {economy.laus.filter((row) => row.measure === "unemployment_rate").map((row) => (
                <tr key={`${row.year}-${row.month}`}>
                  <td>{row.year}-{String(row.month).padStart(2, "0")}</td>
                  <td>
                    {row.value === null ? "n/a" : `${row.value.toFixed(1)}%${row.preliminary ? " (preliminary)" : ""}`}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      <h3>Market activity (last 3 years)</h3>
      <p className="muted">Since {marketActivity.since}</p>
      <h4>Sales</h4>
      <CoverageNote ratio={marketActivity.sales.coverage_ratio} what="Sales data" />
      {marketActivity.sales.summary && (
        <table>
          <tbody>
            <tr>
              <th scope="row">Arms-length sales</th>
              <td>{formatValue(marketActivity.sales.summary.arms_length_sales, "count")}</td>
            </tr>
            <tr>
              <th scope="row">Median sale price</th>
              <td>{formatValue(marketActivity.sales.summary.median_price, "usd")}</td>
            </tr>
            <tr>
              <th scope="row">Sales volume</th>
              <td>{formatValue(marketActivity.sales.summary.total_volume, "usd")}</td>
            </tr>
            <tr>
              <th scope="row">Parcels transferred</th>
              <td>{formatValue(marketActivity.sales.summary.parcel_transfers, "count")}</td>
            </tr>
          </tbody>
        </table>
      )}
      <h4>Permits</h4>
      <CoverageNote ratio={marketActivity.permits.coverage_ratio} what="Permit data" />
      {marketActivity.permits.summary && (
        <>
          <table>
            <tbody>
              <tr>
                <th scope="row">Permits issued</th>
                <td>{formatValue(marketActivity.permits.summary.permits, "count")}</td>
              </tr>
              <tr>
                <th scope="row">Declared permit cost</th>
                <td>{formatValue(marketActivity.permits.summary.declared_cost_total, "usd")}</td>
              </tr>
            </tbody>
          </table>
          {marketActivity.permits.summary.implausible_cost_excluded > 0 && (
            <p className="note">
              {formatValue(marketActivity.permits.summary.implausible_cost_excluded, "count")} permits with declared cost ≥ $1B
              (likely entry errors) are excluded from cost totals
            </p>
          )}
          <table>
            <thead>
              <tr><th scope="col">Case type</th><th scope="col">Permits</th><th scope="col">Declared cost</th></tr>
            </thead>
            <tbody>
              {marketActivity.permits.summary.by_case_type.map((item, index) => (
                <tr key={`${item.case_type ?? "unknown"}-${index}`}>
                  <th scope="row">{item.case_type ?? "Unknown"}</th>
                  <td>{formatValue(item.permits, "count")}</td>
                  <td>{formatValue(item.declared_cost, "usd")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}

      <h3>Sources</h3>
      <ul className="sources">
        {summary.sources.map((s) => (
          <li key={s.dataset_key}>
            {s.dataset_name}, {s.publisher} ({s.vintage})
            {!s.license_verified && <span className="muted"> &middot; license unverified</span>}
          </li>
        ))}
      </ul>
      <p className="note">
        Method: block-group counts apportioned by land-area share. Margins of error are 90% and exclude
        apportionment error. See {summary.methodology_ref}.
      </p>
    </aside>
  );
}

/** Says when a dataset is missing for all or part of the area, so an absent count is not read as zero. */
function CoverageNote({ ratio, what }: { ratio: number | null; what: string }) {
  if (ratio === null) {
    return <p className="note">{what} is only partly loaded, so counts for this area may be incomplete.</p>;
  }
  if (ratio >= 0.99) return null;
  if (ratio === 0) return <p className="note">{what} is not loaded for this area, so no counts are shown.</p>;
  return (
    <p className="note">
      {what} is loaded for about {Math.round(ratio * 100)}% of this area. Counts cover that part only.
    </p>
  );
}
