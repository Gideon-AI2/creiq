"use client";

import { useEffect, useRef, useState } from "react";

import { api, type SearchResults } from "@/lib/api";

export interface SearchHit {
  kind: "geography" | "parcel" | "establishment";
  id: number;
  label: string;
  detail: string;
  lon: number;
  lat: number;
}

function toHits(results: SearchResults): SearchHit[] {
  return [
    ...results.geographies.map((g) => ({
      kind: "geography" as const, id: g.geography_id, label: g.name,
      detail: g.geography_type.replace("_", " "), lon: g.lon, lat: g.lat,
    })),
    ...results.parcels.map((p) => ({
      kind: "parcel" as const, id: p.parcel_id, label: p.address, detail: "parcel", lon: p.lon, lat: p.lat,
    })),
    ...results.establishments.map((e) => ({
      kind: "establishment" as const, id: e.establishment_id, label: e.name,
      detail: e.address ?? "business", lon: e.lon, lat: e.lat,
    })),
  ];
}

export function SearchBox({ onSelect }: { onSelect: (hit: SearchHit) => void }) {
  const [text, setText] = useState("");
  const [hits, setHits] = useState<SearchHit[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const selectedLabel = useRef<string | null>(null);

  useEffect(() => {
    const q = text.trim();
    if (q.length < 2 || text === selectedLabel.current) {
      setHits(null);
      return;
    }
    const controller = new AbortController();
    const timer = setTimeout(() => {
      api
        .search(q, controller.signal)
        .then((results) => {
          setHits(toHits(results));
          setError(null);
        })
        .catch((e: Error) => {
          if (e.name !== "AbortError") setError(e.message);
        });
    }, 250);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [text]);

  return (
    <div className="search">
      <input
        type="search"
        aria-label="Search places, addresses and businesses"
        placeholder="Search neighborhood, ZIP, address, business"
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      {error && <p className="error">{error}</p>}
      {hits && (
        <ul className="search-results">
          {hits.length === 0 && <li className="muted">No matches in loaded data</li>}
          {hits.map((hit) => (
            <li key={`${hit.kind}-${hit.id}`}>
              <button
                type="button"
                onClick={() => {
                  selectedLabel.current = hit.label;
                  onSelect(hit);
                  setHits(null);
                  setText(hit.label);
                }}
              >
                <span>{hit.label}</span>
                <span className="muted">{hit.detail}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
