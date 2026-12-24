"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { DashboardEmpty } from "@/components/dashboard-ui";
import { HealthBadge } from "@/components/tree-card";
import type { Farmer } from "@/lib/types";
import "./dashboard-view.css";

const number = (value: number) => value.toLocaleString("en-GB", { maximumFractionDigits: 0 });
const dateLabel = (value?: string | null) => {
  if (!value) return "Date unavailable";
  const parsed = new Date(`${value.slice(0, 10)}T00:00:00`);
  return Number.isNaN(parsed.getTime()) ? "Date unavailable" : parsed.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
};
const shortDate = (value: string) => new Date(`${value.slice(0, 10)}T00:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short" });

const SELF_REGISTERED_FILTER = "__self__";

type FarmerTree = Farmer["trees"][number] & { farmer: string; place: string };

function supplierLabel(value: string | null | undefined) {
  if (value === "individual") return "Individual Farmer";
  if (value === "cooperative") return "Cooperative";
  return null;
}

function isSelfRegistered(farmer: Farmer) {
  if (typeof farmer.self_registered === "boolean") return farmer.self_registered;
  return farmer.registered_by_role === "farmer";
}

function registrationSourceLabel(farmer: Farmer) {
  if (isSelfRegistered(farmer)) return "Self-registered";
  return farmer.registered_by_name || "Field officer";
}

function initials(name: string) {
  const parts = name.split(/\s+/).filter(Boolean);
  return ((parts[0]?.[0] ?? "") + (parts[1]?.[0] ?? "")).toUpperCase() || "F";
}

function placeOf(farmer: Farmer) {
  const parts = [farmer.district, farmer.sector, farmer.village].filter(Boolean);
  return parts.length ? parts.join(" · ") : "Place not recorded";
}

function addressOf(farmer: Farmer) {
  return [farmer.province, farmer.district, farmer.sector, farmer.cell, farmer.village, farmer.isibo, farmer.household].filter(Boolean);
}

function speciesOfFarmer(farmer: Farmer) {
  const names = new Set<string>();
  if (farmer.species_name?.trim()) names.add(farmer.species_name.trim());
  for (const tree of farmer.trees) {
    if (tree.species_common_name?.trim()) names.add(tree.species_common_name.trim());
  }
  return [...names];
}

function farmerMatchesSpecies(farmer: Farmer, species: string) {
  if (!species) return true;
  if (farmer.species_name?.trim().toLowerCase() === species.toLowerCase()) return true;
  return farmer.trees.some((tree) => tree.species_common_name?.toLowerCase() === species.toLowerCase());
}

function matchingTrees(farmer: Farmer, species: string) {
  return species
    ? farmer.trees.filter((tree) => tree.species_common_name?.toLowerCase() === species.toLowerCase())
    : farmer.trees;
}

function farmerTreeTotal(farmer: Farmer, species: string) {
  if (species) return matchingTrees(farmer, species).length;
  if (typeof farmer.total_trees === "number") return farmer.total_trees;
  return farmer.trees.length + (farmer.batch_trees ?? 0) + (farmer.forest_trees ?? 0);
}

function healthShares(counts: number[]) {
  const total = counts.reduce((sum, count) => sum + count, 0);
  if (!total) return counts.map(() => 0);
  const exact = counts.map((count) => (count * 100) / total);
  const shares = exact.map((value) => Math.floor(value));
  let remainder = 100 - shares.reduce((sum, value) => sum + value, 0);
  exact
    .map((value, index) => ({ index, fraction: value - Math.floor(value) }))
    .sort((left, right) => right.fraction - left.fraction || left.index - right.index)
    .forEach((item) => {
      if (remainder <= 0) return;
      shares[item.index] += 1;
      remainder -= 1;
    });
  return shares;
}

function isoDate(value: Date) {
  const month = String(value.getMonth() + 1).padStart(2, "0");
  const day = String(value.getDate()).padStart(2, "0");
  return `${value.getFullYear()}-${month}-${day}`;
}

function bucketKey(day: string, grain: "day" | "week" | "month") {
  const date = day.slice(0, 10);
  if (grain === "day") return date;
  if (grain === "month") return `${date.slice(0, 7)}-01`;
  const parsed = new Date(`${date}T00:00:00`);
  parsed.setDate(parsed.getDate() - ((parsed.getDay() + 6) % 7));
  return isoDate(parsed);
}

export function FarmerBoard({
  farmers,
  selectedId,
  onSelect,
  isAdmin = false,
  initialAgent = "",
}: {
  farmers: Farmer[];
  selectedId: string;
  onSelect: (id: string) => void;
  isAdmin?: boolean;
  initialAgent?: string;
}) {
  const [agentFilter, setAgentFilter] = useState(initialAgent);
  const [district, setDistrict] = useState("");
  const [species, setSpecies] = useState("");
  const [query, setQuery] = useState("");
  const [grain, setGrain] = useState<"day" | "week" | "month">("week");
  const [followUp, setFollowUp] = useState<"all" | "condition" | "visit" | "coordinates">("all");
  const [followLimit, setFollowLimit] = useState(8);
  const [treesLimit, setTreesLimit] = useState(12);

  const agentOptions = useMemo(() => {
    const counts = new Map<string, { id: string; name: string; count: number }>();
    let selfCount = 0;
    for (const farmer of farmers) {
      if (isSelfRegistered(farmer)) {
        selfCount += 1;
        continue;
      }
      if (farmer.registered_by) {
        const current = counts.get(farmer.registered_by) ?? {
          id: farmer.registered_by,
          name: farmer.registered_by_name || "Field officer",
          count: 0,
        };
        current.count += 1;
        counts.set(farmer.registered_by, current);
      }
    }
    const agents = [...counts.values()].sort(
      (left, right) => right.count - left.count || left.name.localeCompare(right.name),
    );
    return { agents, selfCount };
  }, [farmers]);

  const districts = useMemo(
    () => [...new Set(farmers.map((farmer) => farmer.district).filter((value): value is string => Boolean(value)))].sort(),
    [farmers],
  );
  const speciesNames = useMemo(
    () => [...new Set(farmers.flatMap((farmer) => speciesOfFarmer(farmer)))].sort((a, b) => a.localeCompare(b)),
    [farmers],
  );
  const narrowed = useMemo(
    () => farmers
      .filter((farmer) => {
        if (!isAdmin || !agentFilter) return true;
        if (agentFilter === SELF_REGISTERED_FILTER) return isSelfRegistered(farmer);
        return !isSelfRegistered(farmer) && farmer.registered_by === agentFilter;
      })
      .filter((farmer) => !district || farmer.district === district)
      .filter((farmer) => farmerMatchesSpecies(farmer, species)),
    [farmers, isAdmin, agentFilter, district, species],
  );
  const selected = useMemo(
    () => narrowed.find((farmer) => farmer.id === selectedId) ?? null,
    [narrowed, selectedId],
  );
  const scope = useMemo(() => (selected ? [selected] : narrowed), [selected, narrowed]);
  const needle = query.trim().toLowerCase();
  const visible = needle
    ? narrowed.filter((farmer) => {
        const haystack = [
          farmer.display_name,
          farmer.phone,
          farmer.district,
          farmer.sector,
          farmer.public_code,
          farmer.species_name,
          farmer.variety_name,
          isAdmin ? registrationSourceLabel(farmer) : null,
        ]
          .filter(Boolean)
          .join(" ")
          .toLowerCase();
        return haystack.includes(needle);
      })
    : narrowed;
  const rows = useMemo(
    () => scope.flatMap((farmer) => matchingTrees(farmer, species).map((tree): FarmerTree => ({ ...tree, farmer: farmer.display_name, place: placeOf(farmer) }))),
    [scope, species],
  );
  const totalRecordedTrees = useMemo(
    () => scope.reduce((sum, farmer) => sum + farmerTreeTotal(farmer, species), 0),
    [scope, species],
  );
  const totalForestTrees = useMemo(
    () => (species ? 0 : scope.reduce((sum, farmer) => sum + (farmer.forest_trees ?? 0), 0)),
    [scope, species],
  );
  const totalBatchTrees = useMemo(
    () => (species ? 0 : scope.reduce((sum, farmer) => sum + (farmer.batch_trees ?? 0), 0)),
    [scope, species],
  );
  const healthy = rows.filter((tree) => tree.status === "surviving").length;
  const moderate = rows.filter((tree) => tree.status === "stressed").length;
  const critical = rows.filter((tree) => tree.status === "dead").length;
  const shares = healthShares([healthy, moderate, critical]);
  const bars = useMemo(() => {
    const totals = new Map<string, number>();
    for (const tree of rows) {
      const key = bucketKey(tree.planting_date, grain);
      totals.set(key, (totals.get(key) ?? 0) + 1);
    }
    const limit = grain === "day" ? 21 : grain === "week" ? 16 : 12;
    return [...totals.entries()].sort(([left], [right]) => left.localeCompare(right)).slice(-limit);
  }, [rows, grain]);
  const peak = Math.max(...bars.map((bar) => bar[1]), 1);
  const follow = rows.flatMap((tree) => {
    const issues: { key: string; label: string; tree: FarmerTree }[] = [];
    if (tree.status === "planted" || tree.status === "unknown") issues.push({ key: "condition", label: "Condition not recorded", tree });
    if (tree.status === "stressed") issues.push({ key: "visit", label: "Needs a visit", tree });
    if (!tree.has_coordinates) issues.push({ key: "coordinates", label: "Missing coordinates", tree });
    return issues.filter((issue) => followUp === "all" || issue.key === followUp);
  });
  const healthRows = [
    { label: "Healthy", color: "#1f8a4c", share: shares[0], count: healthy },
    { label: "Moderate", color: "#c49212", share: shares[1], count: moderate },
    { label: "Critical", color: "#c44536", share: shares[2], count: critical },
  ];
  const hasFilters = Boolean((isAdmin && agentFilter) || district || species);

  if (!farmers.length) {
    return (
      <DashboardEmpty title="No farmers yet">
        {isAdmin
          ? "No farmers have been registered by agents or self-registered yet."
          : "Save a farmer to see their trees, health, and follow-up here."}
      </DashboardEmpty>
    );
  }

  return (
    <div className="dashboard-view">
      <section className="dashboard-toolbar" aria-label="Farmer filters">
        {isAdmin ? (
          <label htmlFor="farmer-agent">Registered by
            <select
              id="farmer-agent"
              value={agentFilter}
              onChange={(event) => {
                setAgentFilter(event.target.value);
                onSelect("");
                setTreesLimit(12);
              }}
            >
              <option value="">All sources ({number(farmers.length)})</option>
              <option value={SELF_REGISTERED_FILTER}>Self-registered ({number(agentOptions.selfCount)})</option>
              {agentOptions.agents.map((agent) => (
                <option key={agent.id} value={agent.id}>
                  {agent.name} ({number(agent.count)})
                </option>
              ))}
            </select>
          </label>
        ) : null}
        <label htmlFor="farmer-district">District
          <select id="farmer-district" value={district} onChange={(event) => { setDistrict(event.target.value); onSelect(""); setTreesLimit(12); }}>
            <option value="">All districts</option>
            {districts.map((name) => <option key={name} value={name}>{name}</option>)}
          </select>
        </label>
        <label htmlFor="farmer-species">Species / Fruits
          <select id="farmer-species" value={species} onChange={(event) => { setSpecies(event.target.value); onSelect(""); setTreesLimit(12); }}>
            <option value="">All species</option>
            {speciesNames.map((name) => <option key={name} value={name}>{name}</option>)}
          </select>
        </label>
        <button
          className="ghost"
          type="button"
          disabled={!hasFilters}
          onClick={() => {
            setAgentFilter("");
            setDistrict("");
            setSpecies("");
            onSelect("");
            setTreesLimit(12);
          }}
        >
          Reset filters
        </button>
        <p className="help">
          {isAdmin
            ? "Filter by agent, self-registration, district, or species. Choose any farmer below to inspect their fruits, trees, health, and follow-up."
            : "District and species apply to the list, the chart, health, and follow-up. The list shows farmers you registered."}
        </p>
      </section>

      <section className="card agent-board" aria-label="Farmer results">
        <div className="agent-strip">
          <div><span>Farmers</span><strong>{number(scope.length)}</strong></div>
          {isAdmin ? (
            <div><span>Self-registered</span><strong>{number(scope.filter((farmer) => isSelfRegistered(farmer)).length)}</strong></div>
          ) : null}
          <div><span>Trees recorded</span><strong>{number(totalRecordedTrees)}</strong></div>
          <div><span>Healthy</span><strong>{number(healthy)}</strong></div>
          <div><span>Needs a visit</span><strong>{number(moderate)}</strong></div>
        </div>
        <div className="page-head">
          <div>
            <h2>Planting activity</h2>
            <p className="help">{selected ? `Trees recorded with ${selected.display_name}.` : "Trees recorded with these farmers."} Daily, weekly, and monthly counts use the planting date.</p>
          </div>
          <div className="filter-chips" role="group" aria-label="Planting period">
            {(["day", "week", "month"] as const).map((choice) => (
              <button key={choice} type="button" aria-pressed={grain === choice} onClick={() => setGrain(choice)}>{choice === "day" ? "Daily" : choice === "week" ? "Weekly" : "Monthly"}</button>
            ))}
          </div>
        </div>
        {bars.length ? (
          <ul className="agent-chart" aria-label={`${grain} plantings`}>
            {bars.map(([key, trees]) => (
              <li className="agent-bar" key={key}>
                <span className="agent-bar-value">{number(trees)}</span>
                <span className="agent-bar-fill" style={{ height: `${Math.max(8, Math.round((trees / peak) * 120))}px` }} />
                <span className="agent-bar-label">{grain === "month" ? new Date(`${key}T00:00:00`).toLocaleDateString("en-GB", { month: "short", year: "numeric" }) : shortDate(key)}</span>
              </li>
            ))}
          </ul>
        ) : <p className="help">No planting dates in this view.</p>}
      </section>

      <section className="card agent-board" aria-label="Farmer list">
        <div className="page-head">
          <div>
            <h2>Farmers</h2>
            <p className="help">Choose a farmer to see that household&apos;s fruits, trees, health, and follow-up. Healthy means surviving. Needs a visit means the tree is stressed.</p>
          </div>
        </div>
        <div className="agent-tools">
          <button type="button" aria-pressed={!selected} onClick={() => { onSelect(""); setTreesLimit(12); }}>All farmers ({number(narrowed.length)})</button>
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder={isAdmin ? "Find a farmer, phone, fruit, or agent" : "Find a farmer"}
            aria-label="Find a farmer"
          />
        </div>
        {!visible.length ? <DashboardEmpty title="No matching farmer">Try another name or clear the filters.</DashboardEmpty> : (
          <div className="table-wrap">
            <table className="agent-table">
              <caption>{isAdmin ? "All registered farmers" : "Farmers you registered"}</caption>
              <thead>
                <tr>
                  <th scope="col">Farmer</th>
                  {isAdmin ? <th scope="col">Registered by</th> : null}
                  {isAdmin ? <th scope="col">Fruits / Species</th> : null}
                  <th scope="col">Trees</th>
                  <th scope="col">Healthy</th>
                  <th scope="col">Needs a visit</th>
                  <th scope="col">Last planting</th>
                </tr>
              </thead>
              <tbody>
                {visible.map((farmer) => {
                  const trees = matchingTrees(farmer, species);
                  const latest = trees.map((tree) => tree.planting_date).sort().at(-1);
                  const farmerSpecies = speciesOfFarmer(farmer);
                  const declaredHealthy = farmer.healthy_tree_count;
                  return (
                    <tr key={farmer.id} className={farmer.id === selected?.id ? "is-selected" : undefined}>
                      <th scope="row">
                        <button
                          type="button"
                          className="agent-pick"
                          aria-pressed={farmer.id === selected?.id}
                          onClick={() => { onSelect(farmer.id); setTreesLimit(12); }}
                        >
                          <span className="agent-mark" aria-hidden="true">{initials(farmer.display_name)}</span>
                          <span>
                            {farmer.display_name}
                            <small>
                              {[
                                supplierLabel(farmer.supplier_type),
                                placeOf(farmer),
                                !isAdmin && farmer.species_name ? [farmer.species_name, farmer.variety_name].filter(Boolean).join(" · ") : null,
                                farmer.public_code || null,
                              ].filter(Boolean).join(" · ")}
                            </small>
                          </span>
                        </button>
                      </th>
                      {isAdmin ? (
                        <td>
                          {isSelfRegistered(farmer) ? (
                            <span className="badge">Self-registered</span>
                          ) : (
                            registrationSourceLabel(farmer)
                          )}
                        </td>
                      ) : null}
                      {isAdmin ? (
                        <td>
                          {farmerSpecies.length
                            ? [farmerSpecies.join(", "), farmer.variety_name].filter(Boolean).join(" · ")
                            : "—"}
                        </td>
                      ) : null}
                      <td>
                        {number(farmerTreeTotal(farmer, species))}
                        {!species && (farmer.forest_trees ?? 0) > 0 ? (
                          <small> ({number(farmer.forest_trees ?? 0)} in forests)</small>
                        ) : null}
                        {!species && (farmer.batch_trees ?? 0) > 0 ? (
                          <small> ({number(farmer.batch_trees ?? 0)} in batches)</small>
                        ) : null}
                        {declaredHealthy != null ? <small> ({number(declaredHealthy)} declared)</small> : null}
                      </td>
                      <td>{number(trees.filter((tree) => tree.status === "surviving").length)}</td>
                      <td>{number(trees.filter((tree) => tree.status === "stressed").length)}</td>
                      <td>{latest ? dateLabel(latest) : "No date"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="card tree-health" aria-label="Tree health">
        <h2>Tree health</h2>
        <ul className="tree-health-list">
          {healthRows.map((row) => (
            <li key={row.label} className="tree-health-row">
              <span className="tree-health-name"><i style={{ background: row.color }} aria-hidden="true" />{row.label}</span>
              <strong>{row.share}%</strong>
              <div className="tree-health-track" role="meter" aria-valuenow={row.share} aria-valuemin={0} aria-valuemax={100} aria-label={`${row.label}, ${number(row.count)} trees`}>
                <span style={{ width: `${row.share}%`, background: row.color }} />
              </div>
            </li>
          ))}
        </ul>
        <p className="help">{healthy + moderate + critical ? `${number(healthy)} surviving, ${number(moderate)} stressed, and ${number(critical)} dead. The percentages are their share of trees with a recorded condition.` : "No tree has a recorded condition yet. Planted trees stay out of these percentages."}</p>
      </section>

      <section className="card" aria-label="Farmer details">
        <h2>{selected ? selected.display_name : "Places"}</h2>
        {selected ? (
          <>
            {isAdmin ? (
              <p>
                <strong>Registered by:</strong>{" "}
                {isSelfRegistered(selected) ? "Self-registered" : registrationSourceLabel(selected)}
                {selected.registered_at ? ` · ${dateLabel(selected.registered_at)}` : ""}
              </p>
            ) : null}
            {supplierLabel(selected.supplier_type) ? <p><strong>Type:</strong> {supplierLabel(selected.supplier_type)}</p> : null}
            {selected.species_name || selected.variety_name ? (
              <p><strong>Cultivates:</strong> {[selected.species_name, selected.variety_name].filter(Boolean).join(" · ")}</p>
            ) : null}
            {selected.area_hectares != null || selected.healthy_tree_count != null ? (
              <p>
                {[
                  selected.area_hectares != null ? `Area: ${selected.area_hectares} ha` : null,
                  selected.healthy_tree_count != null ? `Healthy trees: ${number(selected.healthy_tree_count)}` : null,
                ].filter(Boolean).join(" · ")}
              </p>
            ) : null}
            <p>{addressOf(selected).length ? addressOf(selected).join(", ") : "No address recorded."}</p>
            {selected.phone ? <p className="help">Phone: {selected.phone}. Treat this as sensitive contact information.</p> : <p className="help">No phone recorded.</p>}
            {selected.notes ? <p>{selected.notes}</p> : null}
            <p className="help">{selected.has_login ? "This farmer can sign in." : "No sign-in is linked to this farmer."}</p>
          </>
        ) : (
          <ul>
            {districts.map((name) => (
              <li className="agent-place" key={name}>
                <span>{name}</span>
                <strong>{number(narrowed.filter((farmer) => farmer.district === name).length)}</strong>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="card" aria-label="Recorded trees">
        <h2>Recorded fruits &amp; trees</h2>
        {(totalForestTrees > 0 || totalBatchTrees > 0) ? (
          <p className="help">
            {[
              totalForestTrees > 0 ? `${number(totalForestTrees)} trees in forest stands` : null,
              totalBatchTrees > 0 ? `${number(totalBatchTrees)} trees in batches` : null,
            ].filter(Boolean).join(" · ")}
          </p>
        ) : null}
        {selected && (selected.species_name || selected.healthy_tree_count != null) ? (
          <p className="help">
            Profile summary:{" "}
            {[
              selected.species_name ? [selected.species_name, selected.variety_name].filter(Boolean).join(" · ") : null,
              selected.healthy_tree_count != null ? `${number(selected.healthy_tree_count)} healthy trees declared` : null,
              selected.area_hectares != null ? `${selected.area_hectares} ha` : null,
            ].filter(Boolean).join(" · ")}
          </p>
        ) : null}
        {!rows.length ? <p className="help">No individual trees are recorded with {selected ? "this farmer" : "these farmers"} in this view.</p> : (
          <>
            <ul>
              {rows.slice(0, treesLimit).map((tree) => (
                <li className="agent-issue" key={tree.id}>
                  <span>
                    <Link href={`/trees/${tree.id}`}>{tree.species_common_name ?? "Species"} · {tree.public_code}</Link>
                    <small>
                      {[
                        tree.farmer,
                        tree.category ? tree.category : null,
                        dateLabel(tree.planting_date),
                      ].filter(Boolean).join(" · ")}
                    </small>
                  </span>
                  <HealthBadge status={tree.status} />
                </li>
              ))}
            </ul>
            {rows.length > treesLimit ? (
              <button type="button" className="inline-link" onClick={() => setTreesLimit((value) => value + 20)}>
                Show more ({number(rows.length - treesLimit)} remaining)
              </button>
            ) : null}
          </>
        )}
      </section>

      <section className="card" aria-label="Follow-up">
        <div className="page-head">
          <div>
            <h2>Follow-up</h2>
            <p className="help">Trees awaiting a recorded condition, a visit because the tree is stressed, or a map point.</p>
          </div>
          <div className="filter-chips" role="group" aria-label="Follow-up filter">
            {([["all", "All follow-up"], ["condition", "Condition not recorded"], ["visit", "Needs a visit"], ["coordinates", "Missing coordinates"]] as const).map(([choice, label]) => (
              <button key={choice} type="button" aria-pressed={followUp === choice} onClick={() => { setFollowUp(choice); setFollowLimit(8); }}>{label}</button>
            ))}
          </div>
        </div>
        {!follow.length ? <p className="help">Nothing is waiting in this view.</p> : (
          <>
            <ul>
              {follow.slice(0, followLimit).map((issue) => (
                <li className="agent-issue" key={`${issue.tree.id}-${issue.key}`}>
                  <span>{issue.tree.species_common_name ?? "Species"} · {issue.tree.public_code}<small>{issue.tree.farmer} · {issue.tree.place}</small></span>
                  <strong>{issue.label}</strong>
                </li>
              ))}
            </ul>
            {follow.length > followLimit ? <button type="button" className="inline-link" onClick={() => setFollowLimit((value) => value + 12)}>Show more</button> : null}
          </>
        )}
      </section>
    </div>
  );
}
