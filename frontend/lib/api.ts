import type { Feature, FeatureCollection, Geometry, MultiPolygon, Point, Polygon } from "geojson";

// Empty means same origin: Next proxies /api to the backend (see next.config.mjs).
export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "";
export const BASEMAP_STYLE_URL =
  process.env.NEXT_PUBLIC_BASEMAP_STYLE_URL ?? "https://tiles.openfreemap.org/styles/positron";
export const DEFAULT_COUNTY = process.env.NEXT_PUBLIC_DEFAULT_COUNTY ?? "24510";

export type Collection<G extends Geometry, P> = FeatureCollection<G, P> & { truncated: boolean };

export interface GeographyProps {
  geography_type: string;
  geoid: string;
  name: string;
  vintage: string;
  value: number | null;
  value_moe: number | null;
}

export interface EstablishmentProps {
  name: string | null;
  brand: string | null;
  category_key: string;
  category_name: string;
  group_key: string;
  source_key: string;
  source_category: string;
  address: string | null;
}

export type ParcelOwnerType =
  | "government"
  | "llc"
  | "corporation"
  | "institution"
  | "trust"
  | "individual"
  | "unknown";

export interface ParcelProps {
  source_parcel_id: string;
  owner_type: ParcelOwnerType;
  address: string | null;
  use_group: string | null;
  zoning_code: string | null;
  year_built: number | null;
  structure_area_sqft: number | null;
  assessed_land_value: number | null;
  assessed_improvement_value: number | null;
  last_sale_date: string | null;
  last_sale_price: number | null;
  is_vacant_lot: boolean | null;
  is_vacant_building: boolean | null;
  lot_area_sqm: number;
}

export interface DesignatedAreaProps {
  program: string;
  program_label: string;
  name: string;
  expires_on: string | null;
}

export interface CommunityAssociation {
  name: string;
  community_category: string | null;
  website: string | null;
}

export interface ParcelDetail extends ParcelProps {
  id: number;
  owner_name: string | null;
  designations: { program: string; program_label: string; name: string; expires_on: string | null }[];
  community_associations: CommunityAssociation[];
  history_loaded: {
    sales: boolean;
    permits: boolean;
  };
  history_partial: {
    sales: boolean;
    permits: boolean;
  };
  sales_count: number | null;
  sales: {
    deed_date: string | null;
    price: number | null;
    conveyance_type: string | null;
    is_arms_length: boolean | null;
    sale_number: number | null;
    deed_parcel_count: number;
    deed_total_price: number | null;
  }[];
  permits_count: number | null;
  permits: {
    case_number: string | null;
    case_type: string | null;
    permit_type: string | null;
    description: string | null;
    declared_cost: number | null;
    issued_date: string | null;
    expiration_date: string | null;
    existing_use: string | null;
    proposed_use: string | null;
    reference_url: string | null;
    cost_implausible: boolean;
  }[];
}

export interface GeographyType {
  geography_type: string;
  name: string;
  geographies: number;
}

export interface Category {
  category_key: string;
  name: string;
  parent_key: string | null;
  establishments: number;
}

export interface Estimate {
  variable_key: string;
  label: string;
  unit: "count" | "usd" | "years";
  value: number;
  moe: number | null;
}

export interface SourceStatus {
  dataset_key: string;
  dataset_name: string;
  description: string | null;
  target_table: string | null;
  update_frequency: string | null;
  integration_status: "integrated" | "planned";
  quality_status: string;
  quality_notes: string | null;
  source_name: string;
  publisher: string;
  homepage_url: string | null;
  access_class: "public" | "licensed" | "proprietary";
  license_name: string;
  license_restrictions: string;
  license_verified: boolean;
  geographic_coverage: string | null;
  vintage: string | null;
  effective_date: string | null;
  row_count: number | null;
  ingested_at: string | null;
}

export interface TradeAreaSummary {
  definition: { type: "radius" | "polygon" | "geography"; name?: string; radius_m?: number; geography_type?: string };
  area: { geometry: Polygon | MultiPolygon; area_sqm: number };
  county_geoid: string | null;
  is_estimate: true;
  method: string;
  methodology_ref: string;
  confidence: {
    level: "high" | "medium" | "low";
    block_groups: number;
    block_groups_partial: number;
    coverage_ratio: number;
    partial_weight_share: number | null;
  };
  estimates: Estimate[];
  derived: Record<string, number | null>;
  establishments: {
    /** Share of the area where establishment data is loaded: 0 gives a null total, null is unknown. */
    coverage_ratio: number | null;
    total: number | null;
    groups: { group_key: string; name: string; establishments: number }[];
  };
  parcels: {
    coverage_ratio: number | null;
    by_owner_type: {
      owner_type: ParcelOwnerType;
      parcels: number;
      assessed_value: number | null;
    }[] | null;
    summary: {
      parcels: number;
      vacant_lots: number;
      vacant_buildings: number;
      assessed_value_total: number | null;
      median_year_built: number | null;
    } | null;
  };
  designations: {
    program: string;
    program_label: string;
    name: string;
    share_of_area: number;
  }[];
  market_activity: {
    window_months: 36;
    since: string;
    sales: {
      coverage_ratio: number | null;
      summary: {
        arms_length_sales: number;
        median_price: number | null;
        total_volume: number | null;
        all_transfers: number;
        parcel_transfers: number;
      } | null;
    };
    permits: {
      coverage_ratio: number | null;
      summary: {
        permits: number;
        declared_cost_total: number | null;
        implausible_cost_excluded: number;
        by_case_type: { case_type: string | null; permits: number; declared_cost: number | null }[];
      } | null;
    };
  };
  sources: SourceStatus[];
}

export interface CountyEconomy {
  county_geoid: string;
  county_name: string;
  qcew: {
    year: number;
    qtr: number;
    establishments: number | null;
    month3_emplvl: number | null;
    avg_wkly_wage: number | null;
    oty_month3_emplvl_pct_chg: number | null;
  } | null;
  top_industries: {
    industry_code: string;
    title: string | null;
    month3_emplvl: number | null;
    avg_wkly_wage: number | null;
    lq_month3_emplvl: number | null;
  }[];
  laus: { year: number; month: number; measure: string; value: number | null; preliminary: boolean }[];
}

export interface SearchResults {
  geographies: { geography_id: number; geography_type: string; name: string; lon: number; lat: number }[];
  parcels: { parcel_id: number; address: string; lon: number; lat: number }[];
  establishments: { establishment_id: number; name: string; address: string | null; lon: number; lat: number }[];
}

export type TradeAreaRequest =
  | { type: "radius"; lon: number; lat: number; radius_m: number }
  | { type: "geography"; geography_id: number };

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, init);
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(typeof body?.detail === "string" ? body.detail : `Request failed (${response.status})`);
  }
  return response.json();
}

const query = (params: Record<string, string | undefined>) =>
  new URLSearchParams(Object.entries(params).filter((e): e is [string, string] => e[1] !== undefined)).toString();

export const api = {
  geographyTypes: () => request<GeographyType[]>("/api/v1/geography-types"),
  categories: () => request<Category[]>("/api/v1/business-categories"),
  datasets: () => request<SourceStatus[]>("/api/v1/datasets"),
  geographies: (type: string, variable?: string) =>
    request<Collection<MultiPolygon, GeographyProps>>(
      `/api/v1/geographies?${query({ type, county: DEFAULT_COUNTY, variable })}`,
    ),
  establishments: (bbox: number[]) =>
    request<Collection<Point, EstablishmentProps>>(`/api/v1/establishments?bbox=${bbox.join(",")}`),
  designatedAreas: (bbox: number[], program: string | undefined, signal: AbortSignal) =>
    request<Collection<MultiPolygon, DesignatedAreaProps>>(
      `/api/v1/designated-areas?${query({ bbox: bbox.join(","), program })}`,
      { signal },
    ),
  communityAssociations: (q?: string, district?: number) =>
    request<CommunityAssociation[]>(
      `/api/v1/community-associations?${query({ q, district: district?.toString() })}`,
    ),
  economy: (countyGeoid: string) => request<CountyEconomy>(`/api/v1/economy/${countyGeoid}`),
  parcels: (bbox: number[], ownerType: ParcelOwnerType | undefined, signal: AbortSignal) =>
    request<Collection<MultiPolygon, ParcelProps>>(
      `/api/v1/parcels?${query({ bbox: bbox.join(","), owner_type: ownerType })}`,
      { signal },
    ),
  parcel: (id: number) => request<ParcelDetail>(`/api/v1/parcels/${id}`),
  search: (q: string, signal: AbortSignal) =>
    request<SearchResults>(`/api/v1/search?${query({ q })}`, { signal }),
  tradeArea: (body: TradeAreaRequest) =>
    request<TradeAreaSummary>("/api/v1/trade-areas/summary", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(body),
    }),
};

export type GeographyFeature = Feature<MultiPolygon, GeographyProps>;
