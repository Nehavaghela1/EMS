import { useEffect, useMemo, useState } from "react";
import { listPtSlabs, listTaxSlabs, type PtSlab, type TaxSlab } from "../api";
import { parseApiError } from "../../../shared/api/errors";
import { useMoney } from "../../../shared/hooks/useMoney";
import { useAuth } from "../../../app/auth-context";

/**
 * Package 5 fix 11: each slab table has its filter in the same panel, directly above
 * its rows, so choosing a filter changes what is on screen without scrolling. Nothing
 * names a state, year or regime in code: the states come from the company's own PT
 * rows (the state decides), the country from the company's locale.
 */

const card = {
  background: "#ffffff",
  borderRadius: "10px",
  border: "1px solid #e2e8f0",
  overflow: "hidden",
  boxShadow: "0 1px 3px rgba(0, 0, 0, 0.04)",
} as const;
const bar = {
  padding: "1rem 1.5rem",
  borderBottom: "1px solid #f1f5f9",
  display: "flex",
  flexWrap: "wrap",
  alignItems: "flex-end",
  gap: "1rem",
} as const;
const th = { padding: "12px 16px" } as const;
const td = { padding: "12px 16px" } as const;

export function PtSlabPanel() {
  const { money, mark } = useMoney();
  const [rows, setRows] = useState<PtSlab[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [state, setState] = useState("");

  useEffect(() => {
    listPtSlabs()
      .then(setRows)
      .catch((err) => setError(parseApiError(err).message));
  }, []);

  const states = useMemo(() => [...new Set((rows ?? []).map((r) => r.state))].sort(), [rows]);
  const shown = (rows ?? []).filter((r) => !state || r.state === state);

  return (
    <section style={card} aria-label="Professional tax slabs">
      <div style={bar}>
        <div style={{ flex: 1, minWidth: 200 }}>
          <h3 style={{ margin: 0, fontSize: "1rem", fontWeight: 700 }}>Professional tax slabs</h3>
          <p style={{ margin: "2px 0 0", fontSize: "0.78rem", color: "#64748b" }}>
            Each state sets its own schedule; the rows below are the ones recorded for your company.
          </p>
        </div>
        <label style={{ fontSize: "0.8rem" }}>
          State
          <select className="input" value={state} onChange={(e) => setState(e.target.value)} style={{ display: "block" }}>
            <option value="">All states</option>
            {states.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        </label>
      </div>
      {error && (
        <p role="alert" style={{ padding: "1rem 1.5rem" }} className="text-red-700">
          {error}
        </p>
      )}
      {rows && shown.length === 0 && <p style={{ padding: "1rem 1.5rem", color: "#64748b" }}>No professional tax slabs recorded.</p>}
      {shown.length > 0 && (
        <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.85rem" }}>
          <thead>
            <tr style={{ color: "#64748b", fontSize: "0.72rem", textAlign: "left", background: "#f8fafc" }}>
              <th style={th}>State</th>
              <th style={th}>Monthly income range</th>
              <th style={th}>Monthly tax ({mark})</th>
              <th style={th}>Source</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((s) => (
              <tr key={s.id} style={{ borderTop: "1px solid #f1f5f9" }}>
                <td style={td}>{s.state}</td>
                <td style={{ ...td, fontWeight: 600 }}>
                  {money(s.income_min, "auto")} {s.income_max ? `- ${money(s.income_max, "auto")}` : "and above"}
                </td>
                <td style={{ ...td, fontWeight: 700 }}>{money(s.monthly_amount)}</td>
                <td style={{ ...td, color: "#64748b" }}>{s.source_note || "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

/** "2026-2027" for the year starting in `start`. */
function yearLabel(start: number): string {
  return `${start}-${start + 1}`;
}

export function TaxSlabPanel() {
  const { user } = useAuth();
  const country = user?.locale?.country ?? null;
  const thisYear = new Date().getFullYear();
  const years = [thisYear + 1, thisYear, thisYear - 1, thisYear - 2].map(yearLabel);
  const [year, setYear] = useState(yearLabel(thisYear));
  const [regime, setRegime] = useState("");
  const [rows, setRows] = useState<TaxSlab[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!country) return;
    let live = true;
    setError(null);
    listTaxSlabs(country, year, regime || undefined)
      .then((r) => live && setRows(r))
      .catch((err) => live && setError(parseApiError(err).message));
    return () => {
      live = false;
    };
  }, [country, year, regime]);

  const { money } = useMoney();

  return (
    <section style={card} aria-label="Income tax slabs">
      <div style={bar}>
        <div style={{ flex: 1, minWidth: 200 }}>
          <h3 style={{ margin: 0, fontSize: "1rem", fontWeight: 700 }}>Income tax slabs</h3>
          <p style={{ margin: "2px 0 0", fontSize: "0.78rem", color: "#64748b" }}>
            The slabs recorded for your company&apos;s country. Each row names its source.
          </p>
        </div>
        <label style={{ fontSize: "0.8rem" }}>
          Financial year
          <select className="input" value={year} onChange={(e) => setYear(e.target.value)} style={{ display: "block" }}>
            {years.map((y) => (
              <option key={y} value={y}>
                {y}
              </option>
            ))}
          </select>
        </label>
        <label style={{ fontSize: "0.8rem" }}>
          Regime
          <select className="input" value={regime} onChange={(e) => setRegime(e.target.value)} style={{ display: "block" }}>
            <option value="">All regimes</option>
            <option value="new">New</option>
            <option value="old">Old</option>
          </select>
        </label>
      </div>
      {error && (
        <p role="alert" style={{ padding: "1rem 1.5rem" }} className="text-red-700">
          {error}
        </p>
      )}
      {rows && rows.length === 0 && (
        <p style={{ padding: "1rem 1.5rem", color: "#64748b" }}>No income tax slabs recorded for {year}.</p>
      )}
      {rows && rows.length > 0 && (
        <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.85rem" }}>
          <thead>
            <tr style={{ color: "#64748b", fontSize: "0.72rem", textAlign: "left", background: "#f8fafc" }}>
              <th style={th}>Regime</th>
              <th style={th}>Income slab</th>
              <th style={th}>Tax rate</th>
              <th style={th}>Cess</th>
              <th style={th}>Source</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((s) => (
              <tr key={s.id} style={{ borderTop: "1px solid #f1f5f9" }}>
                <td style={td}>{s.regime}</td>
                <td style={{ ...td, fontWeight: 600 }}>
                  {money(s.min_income, "auto")} {s.max_income ? `- ${money(s.max_income, "auto")}` : "and above"}
                </td>
                <td style={{ ...td, fontWeight: 700 }}>{s.rate_percent}%</td>
                <td style={td}>{s.cess_percent}%</td>
                <td style={{ ...td, color: "#64748b", fontSize: "0.78rem" }}>{s.source_note || "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
