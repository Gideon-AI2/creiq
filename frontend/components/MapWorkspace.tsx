"use client";

import "maplibre-gl/dist/maplibre-gl.css";

import maplibregl, { type GeoJSONSource, type Map as MapLibreMap } from "maplibre-gl";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { Controls, type LayerState, VARIABLES } from "@/components/Controls";
import { SearchBox, type SearchHit } from "@/components/SearchBox";
import { TradeAreaPanel } from "@/components/TradeAreaPanel";
import {
  api, BASEMAP_STYLE_URL, type Category, DEFAULT_COUNTY, type GeographyType, type TradeAreaRequest,
  type TradeAreaSummary,
} from "@/lib/api";
import { formatValue, METERS_PER_MILE, quantileBreaks } from "@/lib/format";
import { addLayers, choroplethPaint, CHOROPLETH_COLORS, groupColors, PARCEL_MIN_ZOOM } from "@/lib/mapLayers";

const EMPTY = { type: "FeatureCollection" as const, features: [] };

function setData(map: MapLibreMap, source: string, data: GeoJSON.GeoJSON) {
  (map.getSource(source) as GeoJSONSource | undefined)?.setData(data);
}

function row(label: string, value: string | number | null | undefined) {
  if (value === null || value === undefined || value === "") return null;
  const tr = document.createElement("tr");
  const th = document.createElement("th");
  th.textContent = label;
  const td = document.createElement("td");
  td.textContent = String(value);
  tr.append(th, td);
  return tr;
}

function appendOwner(root: HTMLElement, ownerName: string | null) {
  const ownerRow = row("Owner", ownerName);
  const table = root.querySelector("table");
  if (ownerRow && table) table.prepend(ownerRow);
}

/** Popup content is built with textContent because names and addresses come from open data. */
function popupContent(heading: string, rows: (HTMLTableRowElement | null)[], footer: string) {
  const root = document.createElement("div");
  root.className = "popup";
  const h = document.createElement("strong");
  h.textContent = heading;
  const table = document.createElement("table");
  table.append(...rows.filter((r): r is HTMLTableRowElement => r !== null));
  const small = document.createElement("small");
  small.textContent = footer;
  root.append(h, table, small);
  return root;
}

function appendDesignations(
  root: HTMLElement,
  designations: NonNullable<Awaited<ReturnType<typeof api.parcel>>["designations"]>,
) {
  const title = document.createElement("h4");
  title.textContent = "Designations";
  root.append(title);
  if (designations.length === 0) {
    const empty = document.createElement("p");
    empty.textContent = "No designated areas found.";
    root.append(empty);
    return;
  }
  const list = document.createElement("ul");
  for (const designation of designations) {
    const item = document.createElement("li");
    item.textContent = `${designation.program_label}: ${designation.name}${
      designation.expires_on ? ` (expires ${designation.expires_on})` : ""
    }`;
    list.append(item);
  }
  root.append(list);
}

function appendCommunityAssociations(
  root: HTMLElement,
  associations: NonNullable<Awaited<ReturnType<typeof api.parcel>>["community_associations"]>,
) {
  const title = document.createElement("h4");
  title.textContent = "Community associations";
  root.append(title);
  if (associations.length === 0) {
    const empty = document.createElement("p");
    empty.textContent = "No matching associations found.";
    root.append(empty);
    return;
  }
  const list = document.createElement("ul");
  for (const association of associations) {
    const item = document.createElement("li");
    if (association.website && /^https?:\/\//i.test(association.website)) {
      const link = document.createElement("a");
      link.href = association.website;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = association.name;
      item.append(link);
    } else {
      item.textContent = association.name;
    }
    if (association.community_category) {
      item.append(document.createTextNode(` · ${association.community_category}`));
    }
    list.append(item);
  }
  root.append(list);
}

function appendSalesHistory(
  root: HTMLElement,
  sales: NonNullable<Awaited<ReturnType<typeof api.parcel>>["sales"]>,
  totalCount: number | null,
  historyLoaded: boolean,
  historyPartial: boolean,
) {
  const title = document.createElement("h4");
  title.textContent = totalCount === null
    ? "Recent sales"
    : historyPartial
      ? `Recent sales (sample load, ${totalCount})`
      : `Recent sales (${totalCount})`;
  if (!historyLoaded || sales.length === 0) {
    const empty = document.createElement("p");
    empty.textContent = historyLoaded ? "No records found." : "Sales history not loaded for this area";
    root.append(title, empty);
    return;
  }
  const table = document.createElement("table");
  table.className = "popup-sales";
  const header = table.createTHead().insertRow();
  for (const label of ["Date", "Price", "Type"]) {
    const th = document.createElement("th");
    th.scope = "col";
    th.textContent = label;
    header.append(th);
  }
  const body = table.createTBody();
  for (const sale of sales) {
    const tr = body.insertRow();
    const date = tr.insertCell();
    date.textContent = sale.deed_date ?? "n/a";
    const price = tr.insertCell();
    const salePrice = sale.price === null ? "n/a" : formatValue(sale.price, "usd");
    price.textContent = sale.deed_parcel_count > 1
      ? `${salePrice} (share of ${formatValue(sale.deed_total_price, "usd")}, ${sale.deed_parcel_count} parcels)`
      : salePrice;
    const type = tr.insertCell();
    type.textContent = sale.conveyance_type?.replace(/^ARMS LENGTH\s+/i, "Arm's length – ") ?? "n/a";
  }
  root.append(title, table);
}

function permitLink(url: string | null) {
  if (!url || !/^https?:\/\//i.test(url)) return null;
  const link = document.createElement("a");
  link.href = url;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  link.textContent = "Accela";
  return link;
}

function appendPermitHistory(
  root: HTMLElement,
  permits: NonNullable<Awaited<ReturnType<typeof api.parcel>>["permits"]>,
  totalCount: number | null,
  historyLoaded: boolean,
  historyPartial: boolean,
) {
  const title = document.createElement("h4");
  title.textContent = totalCount === null
    ? "Recent permits"
    : historyPartial
      ? `Recent permits (sample load, ${totalCount})`
      : `Recent permits (${totalCount})`;
  if (!historyLoaded || permits.length === 0) {
    const empty = document.createElement("p");
    empty.textContent = historyLoaded ? "No records found." : "Permits history not loaded for this area";
    root.append(title, empty);
    return;
  }
  root.append(title);
  for (const permit of permits) {
    const block = document.createElement("div");
    block.className = "popup-permit";
    const meta = document.createElement("p");
    meta.className = "popup-permit-meta";
    const cost = permit.cost_implausible
      ? "flagged"
      : permit.declared_cost === null
        ? "n/a"
        : formatValue(permit.declared_cost, "usd");
    meta.textContent = [
      permit.issued_date ?? "n/a",
      permit.permit_type || permit.case_type || "Permit",
      cost,
    ].join(" · ");
    const details = document.createElement("p");
    details.className = "popup-permit-description";
    const description = permit.description ?? "";
    details.textContent = `${description.slice(0, 90)}${description.length > 90 ? "..." : ""}`;
    const link = permitLink(permit.reference_url);
    if (link) {
      if (details.textContent) details.append(document.createTextNode(" · "));
      details.append(link);
    }
    block.append(meta, details);
    root.append(block);
  }
}

export function MapWorkspace() {
  const container = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MapLibreMap | null>(null);
  const [ready, setReady] = useState(false);
  const [types, setTypes] = useState<GeographyType[]>([]);
  const [categories, setCategories] = useState<Category[]>([]);
  const [layers, setLayers] = useState<LayerState>({
    geographyType: "tract", variable: "median_household_income", businesses: true, group: "", parcels: true,
    ownerType: "all", designatedAreas: false, designatedAreaProgram: "", tool: "radius", radiusMiles: 1,
  });
  const [breaks, setBreaks] = useState<number[]>([]);
  const [zoom, setZoom] = useState(11);
  const [summary, setSummary] = useState<TradeAreaSummary | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const layersRef = useRef(layers);
  layersRef.current = layers;

  const groups = useMemo(() => categories.filter((c) => c.parent_key === null), [categories]);
  const colors = useMemo(() => groupColors(groups.map((g) => g.category_key)), [groups]);
  const variable = VARIABLES.find((v) => v.key === layers.variable);

  const analyze = useCallback((request: TradeAreaRequest) => {
    setBusy(true);
    setError(null);
    api
      .tradeArea(request)
      .then((result) => {
        setSummary(result);
        const map = mapRef.current;
        if (map) setData(map, "trade-area", { type: "Feature", geometry: result.area.geometry, properties: {} });
      })
      .catch((e: Error) => setError(e.message))
      .finally(() => setBusy(false));
  }, []);

  // The results panel narrows the map, which can push the analysed area out of view.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !summary) return;
    map.resize();
    const bounds = new maplibregl.LngLatBounds();
    const visit = (c: unknown): void => {
      if (Array.isArray(c) && typeof c[0] === "number") bounds.extend(c as [number, number]);
      else if (Array.isArray(c)) c.forEach(visit);
    };
    visit((summary.area.geometry as { coordinates: unknown }).coordinates);
    if (bounds.isEmpty()) return;
    // Tested in screen space: on a rotated map getBounds() also encloses off-screen ground.
    const { clientWidth, clientHeight } = map.getContainer();
    const corners = [bounds.getSouthWest(), bounds.getSouthEast(), bounds.getNorthEast(), bounds.getNorthWest()];
    const visible = corners.every((corner) => {
      const { x, y } = map.project(corner);
      return x >= 0 && x <= clientWidth && y >= 0 && y <= clientHeight;
    });
    if (!visible) {
      map.fitBounds(bounds, { padding: 40, maxZoom: map.getZoom() });
    }
  }, [summary]);

  useEffect(() => {
    Promise.all([api.geographyTypes(), api.categories()])
      .then(([t, c]) => {
        setTypes(t);
        setCategories(c);
      })
      .catch((e: Error) => setError(`Cannot reach the CREIQ API: ${e.message}`));
  }, []);

  // Create the map once the category colours are known.
  useEffect(() => {
    if (!container.current || groups.length === 0 || mapRef.current) return;
    const map = new maplibregl.Map({
      container: container.current, style: BASEMAP_STYLE_URL, center: [-98.5, 39.8], zoom: 3,
    });
    mapRef.current = map;
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
    map.addControl(new maplibregl.ScaleControl({ unit: "imperial" }));
    map.on("load", () => {
      addLayers(map, colors);
      setReady(true);
    });
    map.on("zoom", () => setZoom(map.getZoom()));
    map.on("click", (event) => {
      const hits = map.queryRenderedFeatures(event.point, {
        layers: ["establishments-circle", "parcels-fill", "boundaries-fill"],
      });
      const top = hits.find((hit) => hit.layer.id === "establishments-circle")
        ?? hits.find((hit) => hit.layer.id === "parcels-fill")
        ?? hits.find((hit) => hit.layer.id === "boundaries-fill");
      const p = top?.properties ?? {};
      if (top?.layer.id === "establishments-circle") {
        new maplibregl.Popup().setLngLat(event.lngLat).setDOMContent(
          popupContent(p.name || "Unnamed business", [
            row("Category", p.category_name), row("Brand", p.brand), row("Address", p.address),
            row("OSM tag", p.source_category),
          ], "Source: OpenStreetMap contributors (ODbL)"),
        ).addTo(map);
        return;
      }
      if (top?.layer.id === "parcels-fill") {
        const assessed = (p.assessed_land_value ?? 0) + (p.assessed_improvement_value ?? 0);
        const content = popupContent(p.address || `Parcel ${p.source_parcel_id}`, [
          row("Use", p.use_group), row("Zoning", p.zoning_code), row("Year built", p.year_built),
          row("Assessed value", assessed ? formatValue(assessed, "usd") : null),
          row("Last sale", p.last_sale_price ? `${formatValue(p.last_sale_price, "usd")} (${p.last_sale_date})` : null),
          row("Vacant", p.is_vacant_building ? "Vacant building" : p.is_vacant_lot ? "Vacant lot" : null),
        ], "Source: Baltimore City Real Property (license unverified)");
        const popup = new maplibregl.Popup({ maxWidth: "340px" })
          .setLngLat(event.lngLat).setDOMContent(content).addTo(map);
        const parcelId = Number(top.id);
        if (Number.isSafeInteger(parcelId)) {
          api.parcel(parcelId).then((detail) => {
            if (!popup.isOpen()) return;
            appendOwner(content, detail.owner_name);
            appendDesignations(content, detail.designations);
            appendCommunityAssociations(content, detail.community_associations);
            appendSalesHistory(
              content, detail.sales.slice(0, 5), detail.sales_count,
              detail.history_loaded.sales, detail.history_partial.sales,
            );
            appendPermitHistory(
              content, detail.permits.slice(0, 5), detail.permits_count,
              detail.history_loaded.permits, detail.history_partial.permits,
            );
            const source = document.createElement("small");
            source.textContent = "Sales and permits: Baltimore City DHCD CoDeMap (license unverified)";
            content.append(source);
            popup.setLngLat(popup.getLngLat());
          }).catch(() => {});
        }
        return;
      }
      const current = layersRef.current;
      if (current.tool === "radius") {
        analyze({
          type: "radius", lon: event.lngLat.lng, lat: event.lngLat.lat,
          radius_m: current.radiusMiles * METERS_PER_MILE,
        });
      } else if (top?.layer.id === "boundaries-fill" && typeof top.id === "number") {
        analyze({ type: "geography", geography_id: top.id });
      }
    });
    return () => {
      map.remove();
      mapRef.current = null;
      setReady(false);
    };
  }, [groups.length, colors, analyze]);

  // Frame the default market and load its businesses.
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return;
    api
      .geographies("county")
      .then((counties) => {
        const bounds = new maplibregl.LngLatBounds();
        counties.features.forEach((f) => f.geometry.coordinates.flat(2).forEach((c) => bounds.extend(c as [number, number])));
        if (bounds.isEmpty()) {
          setNotice(`No data is loaded for county ${DEFAULT_COUNTY}. Run the ingestion first.`);
          return;
        }
        map.fitBounds(bounds, { padding: 40, duration: 0 });
        return api
          .establishments([bounds.getWest(), bounds.getSouth(), bounds.getEast(), bounds.getNorth()])
          .then((data) => setData(map, "establishments", data));
      })
      .catch((e: Error) => setError(e.message));
  }, [ready]);

  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return;
    let stale = false;
    api
      .geographies(layers.geographyType, layers.variable || undefined)
      .then((data) => {
        if (stale) return;
        const values = data.features.map((f) => f.properties.value).filter((v): v is number => v !== null);
        const next = layers.variable ? quantileBreaks(values, CHOROPLETH_COLORS.length) : [];
        setBreaks(next);
        setData(map, "boundaries", data);
        map.setPaintProperty(
          "boundaries-fill", "fill-color",
          layers.variable && values.length > 0 ? choroplethPaint(next) : "rgba(0,0,0,0)",
        );
        setNotice(layers.variable && values.length === 0
          ? "This variable is not published for the selected geography." : null);
      })
      .catch((e: Error) => setError(e.message));
    return () => {
      stale = true;
    };
  }, [ready, layers.geographyType, layers.variable]);

  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return;
    map.setLayoutProperty("establishments-circle", "visibility", layers.businesses ? "visible" : "none");
    map.setFilter("establishments-circle", layers.group ? ["==", ["get", "group_key"], layers.group] : null);
    map.setLayoutProperty("parcels-fill", "visibility", layers.parcels ? "visible" : "none");
    map.setFilter(
      "parcels-fill",
      layers.ownerType === "all" ? null : ["==", ["get", "owner_type"], layers.ownerType],
    );
  }, [ready, layers.businesses, layers.group, layers.parcels, layers.ownerType]);

  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return;
    map.setLayoutProperty("designated-areas-fill", "visibility", layers.designatedAreas ? "visible" : "none");
    map.setLayoutProperty("designated-areas-line", "visibility", layers.designatedAreas ? "visible" : "none");
    let controller = new AbortController();
    if (!layers.designatedAreas) {
      setData(map, "designated-areas", EMPTY);
      return;
    }
    const load = () => {
      controller.abort();
      controller = new AbortController();
      const bounds = map.getBounds();
      api
        .designatedAreas(
          [bounds.getWest(), bounds.getSouth(), bounds.getEast(), bounds.getNorth()],
          layers.designatedAreaProgram || undefined,
          controller.signal,
        )
        .then((data) => setData(map, "designated-areas", data))
        .catch((e: Error) => {
          if (e.name !== "AbortError") setData(map, "designated-areas", EMPTY);
        });
    };
    load();
    map.on("moveend", load);
    return () => {
      controller.abort();
      map.off("moveend", load);
    };
  }, [ready, layers.designatedAreas, layers.designatedAreaProgram]);

  // Parcels are only fetched for the viewport, and only once zoomed in.
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map || !layers.parcels) return;
    let controller = new AbortController();
    const load = () => {
      controller.abort();
      controller = new AbortController();
      if (map.getZoom() < PARCEL_MIN_ZOOM) {
        setData(map, "parcels", EMPTY);
        return;
      }
      const b = map.getBounds();
      api
        .parcels([b.getWest(), b.getSouth(), b.getEast(), b.getNorth()], controller.signal)
        .then((data) => setData(map, "parcels", data))
        .catch((e: Error) => {
          if (e.name !== "AbortError") setData(map, "parcels", EMPTY);
        });
    };
    load();
    map.on("moveend", load);
    return () => {
      controller.abort();
      map.off("moveend", load);
    };
  }, [ready, layers.parcels]);

  const onSearchSelect = (hit: SearchHit) => {
    mapRef.current?.flyTo({ center: [hit.lon, hit.lat], zoom: hit.kind === "geography" ? 13 : 17 });
    if (hit.kind === "geography") analyze({ type: "geography", geography_id: hit.id });
  };

  const clearSummary = () => {
    setSummary(null);
    if (mapRef.current) setData(mapRef.current, "trade-area", EMPTY);
  };

  return (
    <div className="workspace">
      <aside className="panel controls">
        <SearchBox onSelect={onSearchSelect} />
        <Controls
          layers={layers} onChange={setLayers} types={types} groups={groups} colors={colors}
          breaks={breaks} variable={variable} parcelsVisible={zoom >= PARCEL_MIN_ZOOM}
        />
        {busy && <p className="muted">Calculating trade area…</p>}
        {notice && <p className="note">{notice}</p>}
        {error && <p className="error" role="alert">{error}</p>}
      </aside>
      <div ref={container} className="map" data-testid="map" />
      {summary && <TradeAreaPanel summary={summary} onClose={clearSummary} />}
    </div>
  );
}
