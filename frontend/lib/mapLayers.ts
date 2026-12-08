import type { ExpressionSpecification, Map as MapLibreMap } from "maplibre-gl";

export const CHOROPLETH_COLORS = ["#eff3ff", "#bdd7e7", "#6baed6", "#3182bd", "#08519c"];
export const NO_DATA_COLOR = "#d9d9d9";
export const PARCEL_MIN_ZOOM = 15;
export const DESIGNATED_AREA_COLORS: Record<string, string> = {
  md_opportunity_zone_2: "#d1495b",
  md_opportunity_zone_1: "#0077b6",
  md_enterprise_zone: "#6a4c93",
  md_enterprise_zone_focus_area: "#f08c00",
  md_sustainable_community: "#2a9d8f",
  md_brni_area: "#84a98c",
  md_arts_entertainment_district: "#d63384",
  baltimore_chap_historic_district: "#9c6644",
};

const GROUP_PALETTE = [
  "#e4572e", "#2e86ab", "#7b2d8e", "#d98e04", "#1b998b", "#8d6a4f",
  "#c2185b", "#546e7a", "#3d5a80", "#6a994e", "#b5179e", "#9e9e9e",
];

export function groupColors(groupKeys: string[]): Record<string, string> {
  return Object.fromEntries(groupKeys.map((key, i) => [key, GROUP_PALETTE[i % GROUP_PALETTE.length]]));
}

// The cast is needed because the maplibre typings omit the "typeof" operator.
const NO_VALUE = ["!=", ["typeof", ["get", "value"]], "number"] as unknown as ExpressionSpecification;

export function choroplethPaint(breaks: number[]): ExpressionSpecification {
  if (breaks.length === 0) return ["case", NO_VALUE, NO_DATA_COLOR, CHOROPLETH_COLORS[2]];
  const steps: (string | number)[] = [CHOROPLETH_COLORS[0]];
  breaks.forEach((value, i) => steps.push(value, CHOROPLETH_COLORS[i + 1]));
  const step = ["step", ["get", "value"], ...steps] as unknown as ExpressionSpecification;
  return ["case", NO_VALUE, NO_DATA_COLOR, step];
}

const EMPTY = { type: "FeatureCollection" as const, features: [] };

/** Adds every CREIQ source and layer once; data is filled in by the workspace. */
export function addLayers(map: MapLibreMap, colors: Record<string, string>): void {
  for (const id of ["boundaries", "parcels", "establishments", "trade-area", "designated-areas"]) {
    map.addSource(id, { type: "geojson", data: EMPTY });
  }
  map.addLayer({
    id: "boundaries-fill",
    type: "fill",
    source: "boundaries",
    paint: { "fill-color": "rgba(0,0,0,0)", "fill-opacity": 0.6 },
  });
  map.addLayer({
    id: "boundaries-line",
    type: "line",
    source: "boundaries",
    paint: { "line-color": "#1f3a5f", "line-width": 0.8, "line-opacity": 0.7 },
  });
  map.addLayer({
    id: "parcels-fill",
    type: "fill",
    source: "parcels",
    minzoom: PARCEL_MIN_ZOOM,
    paint: {
      "fill-color": ["case", ["any", ["get", "is_vacant_lot"], ["get", "is_vacant_building"]], "#d1495b", "#f4d58d"],
      "fill-opacity": 0.45,
      "fill-outline-color": "#6b4f1d",
    },
  });
  map.addLayer({
    id: "designated-areas-fill",
    type: "fill",
    source: "designated-areas",
    paint: {
      "fill-color": designatedAreaColorMatch(),
      "fill-opacity": 0.08,
    },
  });
  map.addLayer({
    id: "designated-areas-line",
    type: "line",
    source: "designated-areas",
    paint: { "line-color": designatedAreaColorMatch(), "line-width": 1.5, "line-opacity": 0.9 },
  });
  map.addLayer({
    id: "trade-area-fill",
    type: "fill",
    source: "trade-area",
    paint: { "fill-color": "#f77f00", "fill-opacity": 0.12 },
  });
  map.addLayer({
    id: "trade-area-line",
    type: "line",
    source: "trade-area",
    paint: { "line-color": "#d62828", "line-width": 2.5 },
  });
  const match: unknown[] = ["match", ["get", "group_key"]];
  Object.entries(colors).forEach(([key, color]) => match.push(key, color));
  match.push("#9e9e9e");
  map.addLayer({
    id: "establishments-circle",
    type: "circle",
    source: "establishments",
    paint: {
      "circle-color": match as ExpressionSpecification,
      "circle-radius": ["interpolate", ["linear"], ["zoom"], 10, 2, 14, 4.5, 17, 7],
      "circle-stroke-color": "#ffffff",
      "circle-stroke-width": 0.8,
    },
  });
}

function designatedAreaColorMatch(): ExpressionSpecification {
  const match: unknown[] = ["match", ["get", "program"]];
  Object.entries(DESIGNATED_AREA_COLORS).forEach(([program, color]) => match.push(program, color));
  match.push("#7b2d8e");
  return match as ExpressionSpecification;
}
