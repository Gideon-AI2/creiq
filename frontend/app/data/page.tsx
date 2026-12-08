"use client";

import { useEffect, useState } from "react";

import { api, type SourceStatus } from "@/lib/api";
import { formatValue } from "@/lib/format";

export default function DataSources() {
  const [rows, setRows] = useState<SourceStatus[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.datasets().then(setRows).catch((e: Error) => setError(e.message));
  }, []);

  return (
    <div className="page">
      <h1>Data sources</h1>
      <p className="muted">
        Every dataset CREIQ uses or plans to use, with its license position and what is currently loaded.
        Planned datasets have no data behind them yet.
      </p>
      {error && <p className="error" role="alert">{error}</p>}
      {rows && (
        <table className="registry">
          <thead>
            <tr>
              <th>Dataset</th><th>Publisher</th><th>Access</th><th>License</th><th>Status</th>
              <th>Vintage</th><th>Rows</th><th>Loaded</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={`${r.dataset_key}-${r.geographic_coverage ?? ""}`}>
                <td>
                  <strong>{r.dataset_name}</strong>
                  <div className="muted">{r.geographic_coverage ?? r.description ?? ""}</div>
                </td>
                <td>{r.homepage_url ? <a href={r.homepage_url} rel="noreferrer" target="_blank">{r.publisher}</a> : r.publisher}</td>
                <td><span className={`badge access-${r.access_class}`}>{r.access_class}</span></td>
                <td title={r.license_restrictions}>
                  {r.license_name}
                  {!r.license_verified && <div className="muted">unverified, do not redistribute</div>}
                </td>
                <td>{r.integration_status}</td>
                <td>{r.vintage ?? "-"}</td>
                <td className="num">{r.row_count === null ? "-" : formatValue(r.row_count, "count")}</td>
                <td>{r.ingested_at ? new Date(r.ingested_at).toLocaleDateString() : "-"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
