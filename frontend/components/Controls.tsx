"use client";

import type { Category, GeographyType, ParcelOwnerType } from "@/lib/api";
import { formatCompact } from "@/lib/format";
import {
  CHOROPLETH_COLORS,
  DESIGNATED_AREA_COLORS,
  NO_DATA_COLOR,
  PARCEL_MIN_ZOOM,
} from "@/lib/mapLayers";

export interface LayerState {
  geographyType: string;
  variable: string;
  businesses: boolean;
  group: string;
  parcels: boolean;
  ownerType: "all" | ParcelOwnerType;
  designatedAreas: boolean;
  designatedAreaProgram: string;
  tool: "radius" | "area";
  radiusMiles: number;
}

export interface VariableOption {
  key: string;
  label: string;
  unit: string;
  source: string;
}

/** Variables offered for shading. Medians are published values; counts are per geography, not densities. */
export const VARIABLES: VariableOption[] = [
  { key: "median_household_income", label: "Median household income", unit: "usd", source: "ACS 5-year" },
  { key: "population_total", label: "Total population", unit: "count", source: "ACS 5-year" },
  { key: "median_home_value", label: "Median home value", unit: "usd", source: "ACS 5-year" },
  { key: "median_gross_rent", label: "Median gross rent", unit: "usd", source: "ACS 5-year" },
  { key: "median_age", label: "Median age", unit: "years", source: "ACS 5-year" },
  { key: "jobs_total", label: "Jobs located in area (block groups only)", unit: "count", source: "LEHD LODES" },
];

const RADII = [0.5, 1, 3, 5];
const DESIGNATED_AREA_PROGRAMS = [
  ["", "All programs"],
  ["md_opportunity_zone_2", "Opportunity Zone 2.0 (designated 2026)"],
  ["md_opportunity_zone_1", "Opportunity Zone 1.0"],
  ["md_enterprise_zone", "Enterprise Zone"],
  ["md_enterprise_zone_focus_area", "Enterprise Zone Focus Area"],
  ["md_sustainable_community", "Sustainable Community"],
  ["md_brni_area", "BRNI area"],
  ["md_arts_entertainment_district", "Arts & Entertainment District"],
  ["baltimore_chap_historic_district", "CHAP historic district"],
] as const;
const OWNER_TYPES: { value: "all" | ParcelOwnerType; label: string }[] = [
  { value: "all", label: "All owner types" },
  { value: "government", label: "Government" },
  { value: "llc", label: "LLC" },
  { value: "corporation", label: "Corporation" },
  { value: "institution", label: "Institution" },
  { value: "trust", label: "Trust" },
  { value: "individual", label: "Individual" },
  { value: "unknown", label: "Unknown" },
];

interface Props {
  layers: LayerState;
  onChange: (next: LayerState) => void;
  types: GeographyType[];
  groups: Category[];
  colors: Record<string, string>;
  breaks: number[];
  variable: VariableOption | undefined;
  parcelsVisible: boolean;
}

export function Controls({ layers, onChange, types, groups, colors, breaks, variable, parcelsVisible }: Props) {
  const set = (patch: Partial<LayerState>) => onChange({ ...layers, ...patch });
  const edges = variable ? breaks.map((b) => formatCompact(b, variable.unit)) : [];

  return (
    <>
      <section>
        <h2>Trade area</h2>
        <div className="segmented" role="group" aria-label="Trade area tool">
          <button type="button" aria-pressed={layers.tool === "radius"} onClick={() => set({ tool: "radius" })}>
            Radius
          </button>
          <button type="button" aria-pressed={layers.tool === "area"} onClick={() => set({ tool: "area" })}>
            Boundary
          </button>
        </div>
        {layers.tool === "radius" ? (
          <label>
            Radius
            <select value={layers.radiusMiles} onChange={(e) => set({ radiusMiles: Number(e.target.value) })}>
              {RADII.map((r) => <option key={r} value={r}>{r} mi</option>)}
            </select>
          </label>
        ) : null}
        <p className="note">
          {layers.tool === "radius"
            ? "Click the map to analyze the area around a point."
            : "Click a boundary on the map to analyze it."}
        </p>
      </section>

      <section>
        <h2>Boundaries</h2>
        <label>
          Geography
          <select value={layers.geographyType} onChange={(e) => set({ geographyType: e.target.value })}>
            {types.filter((t) => t.geographies > 0).map((t) => (
              <option key={t.geography_type} value={t.geography_type}>{t.name}</option>
            ))}
          </select>
        </label>
        <label>
          Shade by
          <select value={layers.variable} onChange={(e) => set({ variable: e.target.value })}>
            <option value="">None</option>
            {VARIABLES.map((v) => <option key={v.key} value={v.key}>{v.label}</option>)}
          </select>
        </label>
        {variable && breaks.length > 0 && (
          <div className="legend" aria-label="Map legend">
            {CHOROPLETH_COLORS.slice(0, breaks.length + 1).map((color, i) => (
              <span key={color}>
                <i style={{ background: color }} />
                {legendLabel(i, edges)}
              </span>
            ))}
            <span><i style={{ background: NO_DATA_COLOR }} />No data</span>
            <p className="muted">Source: {variable.source}. Classes are quantiles.</p>
          </div>
        )}
      </section>

      <section>
        <h2>Layers</h2>
        <label className="check">
          <input type="checkbox" checked={layers.businesses} onChange={(e) => set({ businesses: e.target.checked })} />
          Businesses (OpenStreetMap)
        </label>
        <label>
          Category
          <select value={layers.group} disabled={!layers.businesses} onChange={(e) => set({ group: e.target.value })}>
            <option value="">All categories</option>
            {groups.map((g) => <option key={g.category_key} value={g.category_key}>{g.name}</option>)}
          </select>
        </label>
        {layers.businesses && (
          <div className="legend swatches">
            {groups.map((g) => (
              <span key={g.category_key}><i className="dot" style={{ background: colors[g.category_key] }} />{g.name}</span>
            ))}
          </div>
        )}
        <label className="check">
          <input type="checkbox" checked={layers.parcels} onChange={(e) => set({ parcels: e.target.checked })} />
          Parcels
        </label>
        <label>
          Owner type
          <select
            value={layers.ownerType}
            disabled={!layers.parcels}
            onChange={(e) => set({ ownerType: e.target.value as LayerState["ownerType"] })}
          >
            {OWNER_TYPES.map((ownerType) => (
              <option key={ownerType.value} value={ownerType.value}>{ownerType.label}</option>
            ))}
          </select>
        </label>
        {layers.parcels && !parcelsVisible && (
          <p className="note">Zoom in to level {PARCEL_MIN_ZOOM} to see parcels.</p>
        )}
        <label className="check">
          <input
            type="checkbox"
            checked={layers.designatedAreas}
            onChange={(e) => set({ designatedAreas: e.target.checked })}
          />
          Incentive &amp; historic areas
        </label>
        <label>
          Program
          <select
            value={layers.designatedAreaProgram}
            disabled={!layers.designatedAreas}
            onChange={(e) => set({ designatedAreaProgram: e.target.value })}
          >
            {DESIGNATED_AREA_PROGRAMS.map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
        </label>
        {layers.designatedAreas && (
          <div className="legend designated-area-legend" aria-label="Designated area program legend">
            {DESIGNATED_AREA_PROGRAMS.filter(([key]) => key).map(([key, label]) => (
              <span key={key}>
                <i
                  className="designated-area-swatch"
                  style={{
                    backgroundColor: DESIGNATED_AREA_COLORS[key],
                    borderColor: DESIGNATED_AREA_COLORS[key],
                  }}
                />
                {label}
              </span>
            ))}
          </div>
        )}
      </section>
    </>
  );
}

function legendLabel(index: number, edges: string[]): string {
  if (index === 0) return `< ${edges[0]}`;
  if (index === edges.length) return `\u2265 ${edges[index - 1]}`;
  return `${edges[index - 1]} \u2013 ${edges[index]}`;
}
