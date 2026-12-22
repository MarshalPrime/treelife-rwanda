"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { Banner, Field } from "@/components/AppShell";
import { DashboardView } from "@/components/dashboard-view";
import { BuyerRequests } from "@/components/discover";
import { FarmerBoard } from "@/components/farmer-board";
import { HarvestForecast } from "@/components/harvest-forecast";
import { HarvestFeedback, HarvestNotices, HarvestSummary } from "@/components/harvest-insights";
import { TreePlace } from "@/components/forms";
import { RegistrationProgress } from "@/components/registration-progress";
import "@/components/records-ui.css";
import { ApiError, api, apiFile, apiUpload } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n";
import { newRequestId, optionalNumber, todayInput, validateCoordinates, validateDate } from "@/lib/validation";
import type { Farmer, FarmerImportPreview, FarmerImportResult, Page, PlantingRecord, Site, Species } from "@/lib/types";

const LocationPicker = dynamic(() => import("@/components/LocationPicker"), {
  ssr: false,
  loading: () => <p className="help">Loading the map…</p>,
});

type Choice = { id: string; label: string };

function useRequestId() {
  const ref = useRef("");
  if (!ref.current) ref.current = newRequestId();
  return {
    current: () => ref.current,
    rotate: () => {
      ref.current = newRequestId();
    },
  };
}

function message(error: unknown) {
  return error instanceof ApiError ? error.message : "The record could not be saved.";
}

function SavedList({ rows }: { rows: string[] }) {
  if (rows.length === 0) return <p>No records yet.</p>;
  return (
    <ul className="record-list">
      {rows.map((row) => <li key={row}>{row}</li>)}
    </ul>
  );
}

function SelectField({
  label,
  name,
  value,
  options,
  onChange,
  allowEmpty = false,
}: {
  label: string;
  name: string;
  value: string;
  options: Choice[];
  onChange: (value: string) => void;
  allowEmpty?: boolean;
}) {
  return (
    <Field label={label} name={name}>
      <select id={name} value={value} onChange={(event) => onChange(event.target.value)}>
        {allowEmpty ? <option value="">None</option> : null}
        {options.map((option) => <option key={option.id || "empty"} value={option.id}>{option.label}</option>)}
      </select>
    </Field>
  );
}

const farmerAddressLevels = [
  ["province", "Province (Intara)"],
  ["district", "District (Akarere)"],
  ["sector", "Sector (Umurenge)"],
  ["cell", "Cell (Akagari)"],
  ["village", "Village (Umudugudu)"],
] as const;

type FarmerLevel = (typeof farmerAddressLevels)[number][0];

type FarmerForm = {
  display_name: string;
  phone: string;
  supplier_type: string;
  species_name: string;
  variety_name: string;
  area_hectares: string;
  healthy_tree_count: string;
  province: string;
  district: string;
  sector: string;
  cell: string;
  village: string;
  isibo: string;
  household: string;
};

const emptyFarmerForm: FarmerForm = {
  display_name: "",
  phone: "",
  supplier_type: "individual",
  species_name: "",
  variety_name: "",
  area_hectares: "",
  healthy_tree_count: "",
  province: "",
  district: "",
  sector: "",
  cell: "",
  village: "",
  isibo: "",
  household: "",
};

function supplierTypeLabel(value: string | null | undefined) {
  if (value === "individual") return "Individual Farmer";
  if (value === "cooperative") return "Cooperative";
  return value || "—";
}

export function FarmersPage() {
  const { canWrite, user } = useAuth();
  const request = useRequestId();
  const [form, setForm] = useState<FarmerForm>(emptyFarmerForm);
  const [speciesList, setSpeciesList] = useState<Species[]>([]);
  const [placeLists, setPlaceLists] = useState<Record<string, string[]> | null>(null);
  const [useLists, setUseLists] = useState(false);
  const [farmers, setFarmers] = useState<Farmer[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [initialAgent] = useState(() => {
    if (typeof window === "undefined") return "";
    return new URLSearchParams(window.location.search).get("agent") ?? "";
  });
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [addMode, setAddMode] = useState<"manual" | "upload">("manual");
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<FarmerImportPreview | null>(null);
  const [previewing, setPreviewing] = useState(false);
  const [importing, setImporting] = useState(false);
  const [downloadingTemplate, setDownloadingTemplate] = useState(false);

  function load() {
    api<Farmer[]>("/farmers")
      .then(setFarmers)
      .catch((caught: Error) => setError(caught.message));
  }
  useEffect(load, []);

  useEffect(() => {
    api<Species[]>("/species?approved=true")
      .then((rows) => setSpeciesList([...rows].sort((a, b) => a.common_name.localeCompare(b.common_name))))
      .catch(() => setSpeciesList([]));
  }, []);

  useEffect(() => {
    let active = true;
    api<{ places: string[] }>("/locations")
      .then((body) => {
        if (!active) return;
        setPlaceLists({ province: body.places });
        setUseLists(true);
      })
      .catch(() => { if (active) setUseLists(false); });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (!useLists) return;
    const params = new URLSearchParams();
    if (form.province) params.set("province", form.province);
    if (form.district) params.set("district", form.district);
    if (form.sector) params.set("sector", form.sector);
    if (form.cell) params.set("cell", form.cell);
    if ([...params.keys()].length === 0) return;
    let active = true;
    api<{ level: string; places: string[] }>(`/locations?${params}`)
      .then((body) => {
        if (active) setPlaceLists((current) => ({ ...current, [body.level]: body.places }));
      })
      .catch(() => undefined);
    return () => { active = false; };
  }, [useLists, form.province, form.district, form.sector, form.cell]);

  function setPlace(level: FarmerLevel, value: string) {
    const order: FarmerLevel[] = ["province", "district", "sector", "cell", "village"];
    setForm((current) => {
      const next = { ...current, [level]: value };
      let clear = false;
      for (const name of order) {
        if (clear) next[name] = "";
        if (name === level) clear = true;
      }
      return next;
    });
  }

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    const areaRaw = form.area_hectares.trim();
    const treesRaw = form.healthy_tree_count.trim();
    let areaVal: number | null = null;
    if (areaRaw) {
      const parsed = Number(areaRaw);
      if (!Number.isFinite(parsed) || parsed < 0 || parsed > 100000) {
        setError("Area (Ha) must be a number between 0 and 100,000.");
        return;
      }
      areaVal = parsed;
    }
    let treesVal: number | null = null;
    if (treesRaw) {
      if (!/^\d+$/.test(treesRaw)) {
        setError("Number of healthy trees must be a whole number.");
        return;
      }
      treesVal = Number(treesRaw);
    }
    try {
      const created = await api<Farmer>("/farmers", {
        method: "POST",
        body: JSON.stringify({
          display_name: form.display_name.trim(),
          phone: form.phone.trim() || null,
          supplier_type: form.supplier_type || null,
          species_name: form.species_name.trim() || null,
          variety_name: form.variety_name.trim() || null,
          area_hectares: areaVal,
          healthy_tree_count: treesVal,
          province: form.province.trim() || null,
          district: form.district.trim() || null,
          sector: form.sector.trim() || null,
          cell: form.cell.trim() || null,
          village: form.village.trim() || null,
          isibo: form.isibo.trim() || null,
          household: form.household.trim() || null,
          client_request_id: request.current(),
        }),
      });
      setNotice(`${created.display_name} is saved.`);
      setForm(emptyFarmerForm);
      setAdding(false);
      setSelectedId(created.id);
      request.rotate();
      load();
    } catch (caught) {
      setError(message(caught));
    }
  }

  async function downloadTemplate() {
    setError(null);
    setDownloadingTemplate(true);
    try {
      const blob = await apiFile("/farmers/template");
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = "treelife-farmers-template.xlsx";
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
    } catch (caught) {
      setError(message(caught));
    } finally {
      setDownloadingTemplate(false);
    }
  }

  async function handleFileSelect(file: File | null) {
    setUploadFile(file);
    setPreview(null);
    setError(null);
    setNotice(null);
    if (!file) return;
    setPreviewing(true);
    try {
      const body = new FormData();
      body.append("file", file);
      const result = await apiUpload<FarmerImportPreview>("/farmers/import/preview", body);
      setPreview(result);
    } catch (caught) {
      setError(message(caught));
    } finally {
      setPreviewing(false);
    }
  }

  async function confirmImport() {
    if (!uploadFile) return;
    setError(null);
    setNotice(null);
    setImporting(true);
    try {
      const body = new FormData();
      body.append("file", uploadFile);
      const result = await apiUpload<FarmerImportResult>("/farmers/import", body);
      const skippedText = result.skipped_count > 0 ? ` (${result.skipped_count} skipped)` : "";
      setNotice(`Imported ${result.created_count} ${result.created_count === 1 ? "farmer" : "farmers"}${skippedText}.`);
      setUploadFile(null);
      setPreview(null);
      setAdding(false);
      if (result.created[0]) setSelectedId(result.created[0].id);
      load();
    } catch (caught) {
      setError(message(caught));
    } finally {
      setImporting(false);
    }
  }

  const matchedSpecies = speciesList.find(
    (item) => item.common_name.toLowerCase() === form.species_name.trim().toLowerCase(),
  );
  const availableVarieties = matchedSpecies?.varieties ?? [];

  const mine = (user?.role === "field_officer" ? farmers.filter((item) => item.registered_by === user.id) : farmers)
    .slice()
    .sort((left, right) => left.display_name.localeCompare(right.display_name));

  const addForm = (
        <form className="card form" onSubmit={submit}>
          <h2 className="farmer-add-title">Farmer information</h2>
          <div className="row">
            <Field label="Name" name="display_name">
              <input id="display_name" value={form.display_name} onChange={(event) => setForm((current) => ({ ...current, display_name: event.target.value }))} required />
            </Field>
            <Field label="Phone" name="phone" help="Optional. Treat this as sensitive contact information.">
              <input id="phone" value={form.phone} onChange={(event) => setForm((current) => ({ ...current, phone: event.target.value }))} />
            </Field>
          </div>
          <Field label="Type of supplier / farmer" name="supplier_type" help="Choose whether this is an individual farmer or a cooperative.">
            <select id="supplier_type" value={form.supplier_type} onChange={(event) => setForm((current) => ({ ...current, supplier_type: event.target.value }))}>
              <option value="individual">Individual Farmer</option>
              <option value="cooperative">Cooperative</option>
            </select>
          </Field>
          <div className="row">
            <Field label="Species cultivated" name="species_name" help="Optional. Pick from the list or type a species name.">
              <input
                id="species_name"
                list="farmer-species-options"
                value={form.species_name}
                placeholder="e.g. Avocado"
                onChange={(event) => setForm((current) => ({ ...current, species_name: event.target.value }))}
              />
              <datalist id="farmer-species-options">
                {speciesList.map((item) => <option key={item.id} value={item.common_name} />)}
              </datalist>
            </Field>
            <Field label="Variety" name="variety_name" help="Optional. e.g. Hass.">
              <input
                id="variety_name"
                list="farmer-variety-options"
                value={form.variety_name}
                placeholder="e.g. Hass"
                onChange={(event) => setForm((current) => ({ ...current, variety_name: event.target.value }))}
              />
              <datalist id="farmer-variety-options">
                {availableVarieties.map((item) => <option key={item.id} value={item.name} />)}
              </datalist>
            </Field>
          </div>
          <div className="row">
            <Field label="Area (Ha)" name="area_hectares" help="Optional. Cultivated area in hectares.">
              <input
                id="area_hectares"
                inputMode="decimal"
                value={form.area_hectares}
                placeholder="e.g. 2.5"
                onChange={(event) => setForm((current) => ({ ...current, area_hectares: event.target.value }))}
              />
            </Field>
            <Field label="Number of healthy trees" name="healthy_tree_count" help="Optional. Total count of healthy trees.">
              <input
                id="healthy_tree_count"
                inputMode="numeric"
                value={form.healthy_tree_count}
                placeholder="e.g. 10000"
                onChange={(event) => setForm((current) => ({ ...current, healthy_tree_count: event.target.value }))}
              />
            </Field>
          </div>
          {useLists && placeLists ? (
            <div className="row">
              {farmerAddressLevels.map(([level, text], index) => {
                const parent = index === 0 ? "ready" : form[farmerAddressLevels[index - 1][0]];
                const places = placeLists[level] ?? [];
                return (
                  <Field key={level} label={text} name={level}>
                    <select id={level} value={form[level]} disabled={!parent} onChange={(event) => setPlace(level, event.target.value)}>
                      <option value="">{parent ? "Choose" : "Choose the level above"}</option>
                      {form[level] && !places.includes(form[level]) ? <option value={form[level]}>{form[level]}</option> : null}
                      {places.map((place) => <option key={place} value={place}>{place}</option>)}
                    </select>
                  </Field>
                );
              })}
            </div>
          ) : (
            <>
              <div className="row">
                <Field label="Province (Intara)" name="province"><input id="province" value={form.province} onChange={(event) => setPlace("province", event.target.value)} /></Field>
                <Field label="District (Akarere)" name="district"><input id="district" value={form.district} onChange={(event) => setPlace("district", event.target.value)} /></Field>
              </div>
              <div className="row">
                <Field label="Sector (Umurenge)" name="sector"><input id="sector" value={form.sector} onChange={(event) => setPlace("sector", event.target.value)} /></Field>
                <Field label="Cell (Akagari)" name="cell"><input id="cell" value={form.cell} onChange={(event) => setPlace("cell", event.target.value)} /></Field>
              </div>
              <Field label="Village (Umudugudu)" name="village"><input id="village" value={form.village} onChange={(event) => setPlace("village", event.target.value)} /></Field>
            </>
          )}
          <p className="help">Province through village follow the 2019 national village list. Isibo and household are optional.</p>
          <div className="row">
            <Field label="Isibo" name="isibo"><input id="isibo" value={form.isibo} onChange={(event) => setForm((current) => ({ ...current, isibo: event.target.value }))} /></Field>
            <Field label="Household (Urugo)" name="household"><input id="household" value={form.household} onChange={(event) => setForm((current) => ({ ...current, household: event.target.value }))} /></Field>
          </div>
          <div className="actions">
            <button className="primary" type="submit">Save farmer</button>
            <button className="secondary" type="button" onClick={() => setAdding(false)}>Cancel</button>
          </div>
        </form>
  );

  const uploadPanel = (
    <section className="card form" aria-label="Upload farmer document">
      <div className="page-head">
        <div>
          <h2>Upload Excel or CSV list</h2>
          <p className="help">
            Upload a spreadsheet using the exact 12 columns below. Documents with changed, missing, or reordered columns are rejected automatically.
          </p>
        </div>
        <button className="secondary" type="button" disabled={downloadingTemplate} onClick={() => void downloadTemplate()}>
          {downloadingTemplate ? "Downloading…" : "Download template (.xlsx)"}
        </button>
      </div>
      <p className="help">
        <strong>Required columns:</strong>{" "}
        <code>Name | Phone | Type of Supplier | Species | Variety | Area (Ha) | Number of Healthy Trees | Province | District | Sector | Cell | Village</code>{" "}
        <span>(Capital and small letters are treated the same.)</span>
      </p>
      <Field label="Choose Excel (.xlsx) or CSV (.csv) file" name="farmer_document">
        <input
          id="farmer_document"
          type="file"
          accept=".xlsx,.csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,text/csv"
          onChange={(event) => void handleFileSelect(event.target.files?.[0] ?? null)}
        />
      </Field>

      {previewing ? <p className="loading">Validating document structure and reading rows…</p> : null}

      {preview ? (
        <>
          <div className="rec-kpis">
            <div className="rec-kpi"><span>Rows found</span><strong>{preview.total_rows}</strong></div>
            <div className="rec-kpi"><span>Ready to import</span><strong>{preview.valid_count}</strong></div>
            <div className="rec-kpi"><span>Skipped / invalid</span><strong>{preview.invalid_count}</strong></div>
          </div>
          {preview.rows.length > 0 ? (
            <div className="table-wrap">
              <table className="agent-table">
                <caption>Preview of uploaded farmers</caption>
                <thead>
                  <tr>
                    <th scope="col">Row</th>
                    <th scope="col">Name</th>
                    <th scope="col">Phone</th>
                    <th scope="col">Type</th>
                    <th scope="col">Species / Variety</th>
                    <th scope="col">Area (Ha)</th>
                    <th scope="col">Healthy trees</th>
                    <th scope="col">Location</th>
                    <th scope="col">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {preview.rows.map((row) => (
                    <tr key={row.row_number}>
                      <td>{row.row_number}</td>
                      <td>{row.display_name ?? "—"}</td>
                      <td>{row.phone ?? "—"}</td>
                      <td>{supplierTypeLabel(row.supplier_type)}</td>
                      <td>{[row.species_name, row.variety_name].filter(Boolean).join(" · ") || "—"}</td>
                      <td>{row.area_hectares != null ? row.area_hectares : "—"}</td>
                      <td>{row.healthy_tree_count != null ? row.healthy_tree_count.toLocaleString("en-GB") : "—"}</td>
                      <td>{[row.province, row.district, row.sector, row.cell, row.village].filter(Boolean).join(", ") || "—"}</td>
                      <td>{row.valid ? "Ready" : (row.error ?? "Invalid")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="help">The document structure is valid, but no data rows were found below the header.</p>
          )}
        </>
      ) : null}

      <div className="actions">
        <button
          className="primary"
          type="button"
          disabled={!preview || preview.valid_count === 0 || importing}
          onClick={() => void confirmImport()}
        >
          {importing ? "Importing…" : `Import ${preview?.valid_count ?? 0} ${preview?.valid_count === 1 ? "farmer" : "farmers"}`}
        </button>
        <button className="secondary" type="button" onClick={() => setAdding(false)}>Cancel</button>
      </div>
    </section>
  );

  const isAdmin = user?.role === "admin";
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Farmers</h1>
          <p className="lede">
            {isAdmin
              ? "All farmers across the platform — registered by agents or self-registered. Filter by agent, district, or species and open a farmer to inspect their fruits and trees."
              : "Farmers you registered. Choose a name to see their place, trees, health, and follow-up. Do not enter a national ID."}
          </p>
        </div>
        {canWrite ? (
          <button
            className="primary"
            type="button"
            aria-expanded={adding}
            onClick={() => {
              setAdding((open) => !open);
              document.getElementById("main")?.scrollIntoView({ block: "start" });
            }}
          >
            + Add a farmer
          </button>
        ) : null}
      </div>
      {notice ? <Banner tone="success">{notice}</Banner> : null}
      {error ? <Banner tone="error">{error}</Banner> : null}
      {canWrite && adding ? (
        <div className="farmer-add">
          <div className="rec-tabs" role="tablist" aria-label="How to add farmers">
            <button
              type="button"
              role="tab"
              aria-selected={addMode === "manual"}
              className={`rec-tab${addMode === "manual" ? " is-active" : ""}`}
              onClick={() => { setAddMode("manual"); setError(null); }}
            >
              Add one farmer
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={addMode === "upload"}
              className={`rec-tab${addMode === "upload" ? " is-active" : ""}`}
              onClick={() => { setAddMode("upload"); setError(null); }}
            >
              Upload Excel / CSV
            </button>
          </div>
          {addMode === "manual" ? (
            <>
              <RegistrationProgress step={1} steps={["Farmer Information"]} heading="h2" />
              {addForm}
            </>
          ) : uploadPanel}
        </div>
      ) : (
        <FarmerBoard
          farmers={mine}
          selectedId={selectedId}
          onSelect={setSelectedId}
          isAdmin={isAdmin}
          initialAgent={initialAgent}
        />
      )}
    </div>
  );
}

export function NurseryPage() {
  const { canWrite, user } = useAuth();
  const isAdmin = user?.role === "admin";
  const [agentFilter, setAgentFilter] = useState(() => {
    if (typeof window === "undefined") return "";
    return new URLSearchParams(window.location.search).get("agent") ?? "";
  });
  const nurseryRequest = useRequestId();
  const lotRequest = useRequestId();
  const distributionRequest = useRequestId();
  const [sites, setSites] = useState<Site[]>([]);
  const [species, setSpecies] = useState<Species[]>([]);
  const [farmers, setFarmers] = useState<Farmer[]>([]);
  const [lots, setLots] = useState<{ id: string; label: string; nurseryId: string; species: string; remaining: number }[]>([]);
  const [distributions, setDistributions] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [siteId, setSiteId] = useState("");
  const [speciesId, setSpeciesId] = useState("");
  const [quantity, setQuantity] = useState("50");
  const [lotId, setLotId] = useState("");
  const [destinationId, setDestinationId] = useState("");
  const [farmerId, setFarmerId] = useState("");
  const [sendQuantity, setSendQuantity] = useState("10");
  const [nurseryName, setNurseryName] = useState("");
  const [contactPerson, setContactPerson] = useState("");
  const [contact, setContact] = useState("");
  const [place, setPlace] = useState({ province: "", district: "", sector: "", cell: "", village: "", isibo: "", household: "" });
  const [latitude, setLatitude] = useState("");
  const [longitude, setLongitude] = useState("");
  const [seedlings, setSeedlings] = useState([{ key: "seedling-1", speciesId: "", quantity: "" }]);

  function load() {
    Promise.all([
      api<Page<Site>>("/sites?page_size=100"),
      api<Species[]>("/species?approved=true"),
      api<Farmer[]>("/farmers"),
      api<{ id: string; public_code: string; nursery_site_id: string; species_common_name: string | null; quantity_remaining: number }[]>("/seedling-lots"),
      api<{ public_code: string; quantity: number; destination_site_name: string | null; farmer_name: string | null }[]>("/distributions"),
    ]).then(([sitePage, speciesList, farmerList, lotList, sent]) => {
      setSites(sitePage.items);
      setSpecies(speciesList);
      setFarmers(farmerList);
      setLots(lotList.map((lot) => ({
        id: lot.id,
        nurseryId: lot.nursery_site_id,
        species: lot.species_common_name ?? "Species",
        remaining: lot.quantity_remaining,
        label: `${lot.public_code} · ${lot.species_common_name} · ${lot.quantity_remaining} left`,
      })));
      setDistributions(sent.map((row) => `${row.public_code} · ${row.quantity} to ${row.destination_site_name ?? "site"}${row.farmer_name ? ` · ${row.farmer_name}` : ""}`));
      const nurseries = sitePage.items.filter((site) => site.site_type === "nursery_holding");
      setSiteId((current) => current || nurseries[0]?.id || "");
      setSpeciesId((current) => current || speciesList[0]?.id || "");
      setDestinationId((current) => current || sitePage.items[0]?.id || "");
      setLotId((current) => current || lotList[0]?.id || "");
    }).catch((caught: Error) => setError(caught.message));
  }
  useEffect(load, []);

  function setNurseryPlace(field: keyof typeof place, value: string) {
    if (field === "isibo" || field === "household") {
      setPlace((current) => ({ ...current, [field]: value }));
      return;
    }
    const order = ["province", "district", "sector", "cell", "village"] as const;
    setPlace((current) => {
      const next = { ...current, [field]: value };
      let clear = false;
      for (const name of order) {
        if (clear) next[name] = "";
        if (name === field) clear = true;
      }
      return next;
    });
  }

  async function saveNursery(event: React.FormEvent) {
    event.preventDefault();
    const coordinates = validateCoordinates(latitude, longitude);
    if (coordinates) {
      setError(coordinates);
      return;
    }
    const rows = seedlings.filter((row) => row.speciesId || row.quantity.trim());
    if (rows.length === 0) {
      setError("Add at least one species and how many seedlings the nursery has.");
      return;
    }
    for (const row of rows) {
      const count = Number(row.quantity);
      if (!row.speciesId || !Number.isInteger(count) || count < 1) {
        setError("Each seedling row needs a species and a quantity of at least 1.");
        return;
      }
    }
    setError(null);
    try {
      const created = await api<Site>("/sites", {
        method: "POST",
        body: JSON.stringify({
          name: nurseryName.trim(),
          site_type: "nursery_holding",
          contact_person: contactPerson.trim() || null,
          contact: contact.trim() || null,
          province: place.province.trim() || null,
          district: place.district.trim() || null,
          sector: place.sector.trim() || null,
          cell: place.cell.trim() || null,
          village: place.village.trim() || null,
          isibo: place.isibo.trim() || null,
          household: place.household.trim() || null,
          latitude: optionalNumber(latitude),
          longitude: optionalNumber(longitude),
          client_request_id: nurseryRequest.current(),
        }),
      });
      for (const [index, row] of rows.entries()) {
        await api("/seedling-lots", {
          method: "POST",
          body: JSON.stringify({
            nursery_site_id: created.id,
            species_id: row.speciesId,
            quantity_produced: Number(row.quantity),
            produced_on: todayInput(),
            client_request_id: `${nurseryRequest.current()}-lot-${index}`,
          }),
        });
      }
      setNotice(`${created.name} is saved with its seedlings. You can select them when you register a tree.`);
      setNurseryName("");
      setContactPerson("");
      setContact("");
      setPlace({ province: "", district: "", sector: "", cell: "", village: "", isibo: "", household: "" });
      setLatitude("");
      setLongitude("");
      setSeedlings([{ key: newRequestId(), speciesId: "", quantity: "" }]);
      setSiteId(created.id);
      nurseryRequest.rotate();
      load();
    } catch (caught) {
      setError(message(caught));
    }
  }

  async function saveLot(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    try {
      const created = await api<{ public_code: string }>("/seedling-lots", {
        method: "POST",
        body: JSON.stringify({
          nursery_site_id: siteId,
          species_id: speciesId,
          quantity_produced: Number(quantity),
          produced_on: todayInput(),
          client_request_id: lotRequest.current(),
        }),
      });
      setNotice(`${created.public_code} saved.`);
      lotRequest.rotate();
      load();
    } catch (caught) {
      setError(message(caught));
    }
  }

  async function saveDistribution(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    try {
      const created = await api<{ public_code: string }>("/distributions", {
        method: "POST",
        body: JSON.stringify({
          seedling_lot_id: lotId,
          destination_site_id: destinationId,
          farmer_id: farmerId || null,
          quantity: Number(sendQuantity),
          distributed_on: todayInput(),
          client_request_id: distributionRequest.current(),
        }),
      });
      setNotice(`${created.public_code} distributed.`);
      distributionRequest.rotate();
      load();
    } catch (caught) {
      setError(message(caught));
    }
  }

  const allNurseries = sites.filter((site) => site.site_type === "nursery_holding");
  const agentOptions = (() => {
    const counts = new Map<string, { id: string; name: string; count: number }>();
    for (const site of allNurseries) {
      if (!site.registered_by) continue;
      const current = counts.get(site.registered_by) ?? {
        id: site.registered_by,
        name: site.registered_by_name || "Field officer",
        count: 0,
      };
      current.count += 1;
      counts.set(site.registered_by, current);
    }
    return [...counts.values()].sort(
      (left, right) => right.count - left.count || left.name.localeCompare(right.name),
    );
  })();
  const nurseries = isAdmin && agentFilter
    ? allNurseries.filter((site) => site.registered_by === agentFilter)
    : allNurseries;
  const visibleNurseryIds = new Set(nurseries.map((site) => site.id));
  const visibleLots = isAdmin && agentFilter
    ? lots.filter((lot) => visibleNurseryIds.has(lot.nurseryId))
    : lots;
  const totalSeedlings = visibleLots.reduce((sum, lot) => sum + lot.remaining, 0);
  const nurseryChoices = nurseries.map((site) => ({ id: site.id, label: `${site.name} (${site.public_code})` }));
  const siteChoices = sites.map((site) => ({ id: site.id, label: `${site.name} (${site.public_code})` }));
  return (
    <div className="page">
      <h1>Nursery and distribution</h1>
      <p className="lede">
        {isAdmin
          ? "All registered nurseries across the platform, including contact persons, available seedlings, lots, and distributions."
          : "Register a nursery with its place and the seedlings it holds. When you register a tree, you can select that nursery and the seedlings recorded here."}
      </p>
      {isAdmin ? (
        <>
          <section className="dashboard-toolbar" aria-label="Nursery filters">
            <label htmlFor="nursery-agent">Registered by
              <select
                id="nursery-agent"
                value={agentFilter}
                onChange={(event) => setAgentFilter(event.target.value)}
              >
                <option value="">All agents ({allNurseries.length.toLocaleString("en-GB")})</option>
                {agentOptions.map((agent) => (
                  <option key={agent.id} value={agent.id}>
                    {agent.name} ({agent.count.toLocaleString("en-GB")})
                  </option>
                ))}
              </select>
            </label>
            <button className="ghost" type="button" disabled={!agentFilter} onClick={() => setAgentFilter("")}>
              Reset filter
            </button>
          </section>
          <div className="rec-kpis">
            <div className="rec-kpi"><span>Registered nurseries</span><strong>{nurseries.length.toLocaleString("en-GB")}</strong></div>
            <div className="rec-kpi"><span>Seedlings available</span><strong>{totalSeedlings.toLocaleString("en-GB")}</strong></div>
            <div className="rec-kpi"><span>Seedling lots</span><strong>{visibleLots.length.toLocaleString("en-GB")}</strong></div>
            <div className="rec-kpi"><span>Distributions</span><strong>{distributions.length.toLocaleString("en-GB")}</strong></div>
          </div>
        </>
      ) : null}
      {notice ? <Banner tone="success">{notice}</Banner> : null}
      {error ? <Banner tone="error">{error}</Banner> : null}
      {canWrite ? (
        <form className="card form" onSubmit={saveNursery}>
          <h2>Register a nursery</h2>
          <Field label="Nursery name" name="nursery_name">
            <input id="nursery_name" value={nurseryName} onChange={(event) => setNurseryName(event.target.value)} required />
          </Field>
          <div className="row">
            <Field label="Contact person" name="nursery_contact_person">
              <input
                id="nursery_contact_person"
                value={contactPerson}
                onChange={(event) => setContactPerson(event.target.value)}
                placeholder="Owner or manager name"
                required
              />
            </Field>
            <Field label="Contact" name="nursery_contact">
              <input
                id="nursery_contact"
                value={contact}
                onChange={(event) => setContact(event.target.value)}
                placeholder="Phone number, e.g. 0788 123 456"
                required
              />
            </Field>
          </div>
          <TreePlace
            legend="Where the nursery is"
            help="Choose from district down to the village. Isibo and household are entered by name. This address belongs to the nursery."
            province={place.province}
            district={place.district}
            sector={place.sector}
            cell={place.cell}
            village={place.village}
            isibo={place.isibo}
            household={place.household}
            onChange={setNurseryPlace}
          />
          <LocationPicker
            latitude={latitude}
            longitude={longitude}
            onPick={(nextLatitude, nextLongitude) => {
              setLatitude(nextLatitude);
              setLongitude(nextLongitude);
            }}
          />
          <div className="coordinate-pair">
            <div className="row">
              <Field label="Latitude" name="nursery_latitude">
                <input id="nursery_latitude" inputMode="decimal" value={latitude} onChange={(event) => setLatitude(event.target.value)} />
              </Field>
              <Field label="Longitude" name="nursery_longitude">
                <input id="nursery_longitude" inputMode="decimal" value={longitude} onChange={(event) => setLongitude(event.target.value)} />
              </Field>
            </div>
            <p className="help">Filled from the map, or typed here. Leave both empty if this nursery should not appear on the map.</p>
          </div>
          <h2>Seedlings at this nursery</h2>
          <p className="help">Record each species and how many seedlings are there. These are the seedlings you can select when registering a tree.</p>
          {seedlings.map((row, index) => (
            <div className="row" key={row.key}>
              <Field label="Species" name={`seedling_species_${index}`}>
                <select
                  id={`seedling_species_${index}`}
                  value={row.speciesId}
                  onChange={(event) => setSeedlings((current) => current.map((item) => item.key === row.key ? { ...item, speciesId: event.target.value } : item))}
                >
                  <option value="">Choose a species</option>
                  {species.map((item) => <option key={item.id} value={item.id}>{item.common_name}</option>)}
                </select>
              </Field>
              <Field label="Quantity" name={`seedling_quantity_${index}`}>
                <input
                  id={`seedling_quantity_${index}`}
                  inputMode="numeric"
                  value={row.quantity}
                  onChange={(event) => setSeedlings((current) => current.map((item) => item.key === row.key ? { ...item, quantity: event.target.value } : item))}
                />
              </Field>
            </div>
          ))}
          <button
            className="secondary"
            type="button"
            onClick={() => setSeedlings((current) => [...current, { key: newRequestId(), speciesId: "", quantity: "" }])}
          >
            Add another species
          </button>
          <button className="primary" type="submit">Save nursery</button>
        </form>
      ) : null}
      <section className="card">
        <h2>Registered nurseries</h2>
        {nurseries.length === 0 ? <p>No nursery is registered yet.</p> : (
          <ul className="record-list">
            {nurseries.map((site) => {
              const address = [site.province, site.district, site.sector, site.cell, site.village, site.isibo, site.household].filter(Boolean);
              const stock = new Map<string, number>();
              for (const lot of lots.filter((item) => item.nurseryId === site.id)) {
                stock.set(lot.species, (stock.get(lot.species) ?? 0) + lot.remaining);
              }
              const held = [...stock.entries()];
              return (
                <li key={site.id}>
                  <strong>{site.name}</strong>
                  {address.length ? ` · ${address.join(", ")}` : ""}
                  {isAdmin && site.registered_by_name ? (
                    <p className="help">Registered by: {site.registered_by_name}</p>
                  ) : null}
                  {site.contact_person || site.contact ? (
                    <p className="help">
                      {site.contact_person ? `Contact person: ${site.contact_person}` : null}
                      {site.contact_person && site.contact ? " · " : null}
                      {site.contact ? (
                        <>
                          Contact:{" "}
                          {/^[+\d][\d\s()-]{6,}$/.test(site.contact.trim()) ? (
                            <a href={`tel:${site.contact.replace(/[^\d+]/g, "")}`}>{site.contact}</a>
                          ) : (
                            site.contact
                          )}
                        </>
                      ) : null}
                    </p>
                  ) : null}
                  {held.length === 0 ? <p className="help">No seedlings recorded yet.</p> : (
                    <ul>
                      {held.map(([name, count]) => (
                        <li key={name}>{name} · {count === 1 ? "1 seedling left" : `${count} seedlings left`}</li>
                      ))}
                    </ul>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </section>
      {canWrite ? (
        <div className="row">
          <form className="card form" onSubmit={saveLot}>
            <h2>Produce a lot</h2>
            <SelectField label="Nursery" name="nursery_site_id" value={siteId} options={nurseryChoices} onChange={setSiteId} />
            <SelectField label="Species" name="species_id" value={speciesId} options={species.map((item) => ({ id: item.id, label: item.common_name }))} onChange={setSpeciesId} />
            <Field label="Quantity produced" name="quantity_produced"><input id="quantity_produced" value={quantity} onChange={(event) => setQuantity(event.target.value)} /></Field>
            <button className="primary" type="submit">Save seedling lot</button>
          </form>
          <form className="card form" onSubmit={saveDistribution}>
            <h2>Distribute seedlings</h2>
            <SelectField label="Seedling lot" name="seedling_lot_id" value={lotId} options={lots.map((lot) => ({ id: lot.id, label: lot.label }))} onChange={setLotId} />
            <SelectField label="Destination site" name="destination_site_id" value={destinationId} options={siteChoices} onChange={setDestinationId} />
            <SelectField label="Farmer" name="farmer_id" value={farmerId} allowEmpty options={farmers.map((farmer) => ({ id: farmer.id, label: farmer.display_name }))} onChange={setFarmerId} />
            <Field label="Quantity" name="quantity"><input id="quantity" value={sendQuantity} onChange={(event) => setSendQuantity(event.target.value)} /></Field>
            <button className="primary" type="submit">Save distribution</button>
          </form>
        </div>
      ) : null}
      <h2>Lots</h2>
      <SavedList rows={visibleLots.map((lot) => lot.label)} />
      <h2>Distributions</h2>
      <SavedList rows={distributions} />
    </div>
  );
}

type GrowthRecord = {
  id: string;
  public_code: string;
  tree_id: string | null;
  batch_id: string | null;
  target_code: string | null;
  measured_on: string;
  height_m: number | null;
  dbh_cm: number | null;
  survival_count: number | null;
  notes: string | null;
};

type MaintenanceRecord = {
  id: string;
  public_code: string;
  tree_id: string | null;
  batch_id: string | null;
  site_id: string | null;
  target_code: string | null;
  activity_type: string;
  performed_on: string;
  notes: string | null;
};

const CARE_ACTIVITIES: readonly (readonly [string, string])[] = [
  ["watering", "Watering"],
  ["fertilizer", "Fertilizer / Manure"],
  ["weeding", "Weeding"],
  ["mulching", "Mulching"],
  ["pruning", "Pruning"],
  ["pest_control", "Pest / Disease control"],
  ["staking", "Staking"],
  ["environmental", "Environmental care"],
  ["other", "Other"],
];

const CARE_AMOUNT_TYPES = new Set(["watering", "fertilizer", "pest_control"]);

function careActivityLabel(value: string) {
  return CARE_ACTIVITIES.find(([code]) => code === value)?.[1] ?? value.replaceAll("_", " ");
}

function targetHref(item: { tree_id: string | null; batch_id: string | null }): string | null {
  if (item.tree_id) return `/trees/${item.tree_id}`;
  if (item.batch_id) return `/batches/${item.batch_id}`;
  return null;
}

export function MaintenancePage() {
  const { canWrite } = useAuth();
  const [trees, setTrees] = useState<PlantingRecord[]>([]);
  const [batches, setBatches] = useState<PlantingRecord[]>([]);
  const [growthRows, setGrowthRows] = useState<GrowthRecord[]>([]);
  const [workRows, setWorkRows] = useState<MaintenanceRecord[]>([]);
  const [target, setTarget] = useState("");
  const [targetFilter, setTargetFilter] = useState("");

  // Care activity form state
  const [activity, setActivity] = useState("watering");
  const [workDate, setWorkDate] = useState(todayInput);
  const [workAmount, setWorkAmount] = useState("");
  const [workNotes, setWorkNotes] = useState("");
  const [savingWork, setSavingWork] = useState(false);

  // Growth check-in form state
  const [growthDate, setGrowthDate] = useState(todayInput);
  const [height, setHeight] = useState("");
  const [dbh, setDbh] = useState("");
  const [survivalCount, setSurvivalCount] = useState("");
  const [growthNotes, setGrowthNotes] = useState("");
  const [savingGrowth, setSavingGrowth] = useState(false);

  // Feed filters
  const [feedTab, setFeedTab] = useState<"all" | "maintenance" | "growth">("all");
  const [feedSearch, setFeedSearch] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const growthRequest = useRequestId();
  const workRequest = useRequestId();

  function load() {
    setLoading(true);
    Promise.all([
      api<Page<PlantingRecord>>("/trees?page_size=100"),
      api<Page<PlantingRecord>>("/batches?page_size=100"),
      api<GrowthRecord[]>("/growth"),
      api<MaintenanceRecord[]>("/maintenance"),
    ])
      .then(([treePage, batchPage, growth, work]) => {
        setTrees(treePage.items);
        setBatches(batchPage.items);
        setGrowthRows(growth);
        setWorkRows(work);
        const firstChoice = treePage.items[0]
          ? `tree:${treePage.items[0].id}`
          : batchPage.items[0]
            ? `batch:${batchPage.items[0].id}`
            : "";
        setTarget((current) => current || firstChoice);
      })
      .catch((caught: Error) => setError(caught.message))
      .finally(() => setLoading(false));
  }
  useEffect(load, []);

  const allChoices: Choice[] = [
    ...trees.map((item) => ({
      id: `tree:${item.id}`,
      label: `${item.public_code} · ${item.species_common_name ?? "Tree"}${item.farmer_name ? ` · ${item.farmer_name}` : ""}`,
    })),
    ...batches.map((item) => ({
      id: `batch:${item.id}`,
      label: `${item.public_code} · ${item.species_common_name ?? "Batch"} (${item.quantity} trees)${item.farmer_name ? ` · ${item.farmer_name}` : ""}`,
    })),
  ];

  const filterNeedle = targetFilter.trim().toLowerCase();
  const filteredChoices = filterNeedle
    ? allChoices.filter((choice) => choice.label.toLowerCase().includes(filterNeedle) || choice.id === target)
    : allChoices;

  const isBatchSelected = target.startsWith("batch:");

  async function saveWork(event: React.FormEvent) {
    event.preventDefault();
    const [kind, id] = target.split(":");
    if (kind !== "tree" && kind !== "batch") {
      setError("Choose a tree or batch before saving a care activity.");
      return;
    }
    const dateError = validateDate(workDate, "Activity date");
    if (dateError) {
      setError(dateError);
      return;
    }
    const combinedNotes = [
      CARE_AMOUNT_TYPES.has(activity) && workAmount.trim() ? `Amount: ${workAmount.trim()}` : "",
      workNotes.trim(),
    ]
      .filter(Boolean)
      .join(". ");

    setError(null);
    setNotice(null);
    setSavingWork(true);
    try {
      const created = await api<{ public_code: string }>("/maintenance", {
        method: "POST",
        body: JSON.stringify({
          tree_id: kind === "tree" ? id : null,
          batch_id: kind === "batch" ? id : null,
          activity_type: activity,
          performed_on: workDate,
          notes: combinedNotes || null,
          client_request_id: workRequest.current(),
        }),
      });
      setNotice(`${careActivityLabel(activity)} saved (${created.public_code}).`);
      setWorkAmount("");
      setWorkNotes("");
      workRequest.rotate();
      load();
    } catch (caught) {
      setError(message(caught));
    } finally {
      setSavingWork(false);
    }
  }

  async function saveGrowth(event: React.FormEvent) {
    event.preventDefault();
    const [kind, id] = target.split(":");
    if (kind !== "tree" && kind !== "batch") {
      setError("Choose a tree or batch before saving a growth check-in.");
      return;
    }
    const dateError = validateDate(growthDate, "Measurement date");
    if (dateError) {
      setError(dateError);
      return;
    }
    const heightVal = height.trim() ? Number(height) : null;
    const dbhVal = dbh.trim() ? Number(dbh) : null;
    const survivalVal = kind === "batch" && survivalCount.trim() ? Number(survivalCount) : null;
    if (heightVal === null && dbhVal === null && survivalVal === null) {
      setError("Enter a height, trunk diameter, or surviving tree count.");
      return;
    }
    if ((heightVal !== null && (!Number.isFinite(heightVal) || heightVal <= 0)) || (dbhVal !== null && (!Number.isFinite(dbhVal) || dbhVal <= 0))) {
      setError("Height and trunk diameter must be positive numbers.");
      return;
    }
    if (survivalVal !== null && (!Number.isInteger(survivalVal) || survivalVal < 0)) {
      setError("Surviving tree count must be a whole number (0 or more).");
      return;
    }

    setError(null);
    setNotice(null);
    setSavingGrowth(true);
    try {
      const created = await api<{ public_code: string }>("/growth", {
        method: "POST",
        body: JSON.stringify({
          tree_id: kind === "tree" ? id : null,
          batch_id: kind === "batch" ? id : null,
          measured_on: growthDate,
          height_m: heightVal,
          dbh_cm: dbhVal,
          survival_count: survivalVal,
          notes: growthNotes.trim() || null,
          client_request_id: growthRequest.current(),
        }),
      });
      setNotice(`Growth check-in saved (${created.public_code}).`);
      setHeight("");
      setDbh("");
      setSurvivalCount("");
      setGrowthNotes("");
      growthRequest.rotate();
      load();
    } catch (caught) {
      setError(message(caught));
    } finally {
      setSavingGrowth(false);
    }
  }

  type FeedEntry =
    | { kind: "maintenance"; key: string; date: string; code: string; targetCode: string; href: string | null; badge: string; summary: string; notes: string | null }
    | { kind: "growth"; key: string; date: string; code: string; targetCode: string; href: string | null; badge: string; summary: string; notes: string | null };

  const allFeed: FeedEntry[] = [
    ...workRows.map((item): FeedEntry => ({
      kind: "maintenance",
      key: `work:${item.id}`,
      date: item.performed_on,
      code: item.public_code,
      targetCode: item.target_code ?? "Tree",
      href: targetHref(item),
      badge: careActivityLabel(item.activity_type),
      summary: `Done on ${item.performed_on}`,
      notes: item.notes,
    })),
    ...growthRows.map((item): FeedEntry => {
      const metrics = [
        item.height_m != null ? `Height ${item.height_m} m` : null,
        item.dbh_cm != null ? `Diameter ${item.dbh_cm} cm` : null,
        item.survival_count != null ? `${item.survival_count} surviving` : null,
      ].filter(Boolean);
      return {
        kind: "growth",
        key: `growth:${item.id}`,
        date: item.measured_on,
        code: item.public_code,
        targetCode: item.target_code ?? "Tree",
        href: targetHref(item),
        badge: "Growth check-in",
        summary: metrics.length ? `${metrics.join(" · ")} · ${item.measured_on}` : `Measured on ${item.measured_on}`,
        notes: item.notes,
      };
    }),
  ].sort((left, right) => right.date.localeCompare(left.date) || right.code.localeCompare(left.code));

  const feedNeedle = feedSearch.trim().toLowerCase();
  const visibleFeed = allFeed.filter((entry) => {
    if (feedTab !== "all" && entry.kind !== feedTab) return false;
    if (!feedNeedle) return true;
    return [entry.code, entry.targetCode, entry.badge, entry.summary, entry.notes ?? ""]
      .some((part) => part.toLowerCase().includes(feedNeedle));
  });

  return (
    <div className="page rec-page">
      <div className="rec-hero">
        <div className="rec-hero-copy">
          <span className="rec-eyebrow">Tree care &amp; check-ins</span>
          <h1>Maintenance</h1>
          <p className="lede">Log care activities you did on your trees or batches, and track their growth over time.</p>
        </div>
        <div className="rec-hero-actions">
          <div className="rec-kpis">
            <div className="rec-kpi">
              <span>Care activities</span>
              <strong>{workRows.length.toLocaleString("en-GB")}</strong>
            </div>
            <div className="rec-kpi">
              <span>Growth check-ins</span>
              <strong>{growthRows.length.toLocaleString("en-GB")}</strong>
            </div>
          </div>
          {canWrite ? <Link className="secondary" href="/trees/new">+ New tree</Link> : null}
        </div>
      </div>

      {notice ? <Banner tone="success">{notice}</Banner> : null}
      {error ? <Banner tone="error">{error}</Banner> : null}

      {canWrite ? (
        allChoices.length === 0 && !loading ? (
          <section className="card">
            <p className="help">Register a tree or batch first before logging maintenance or growth.</p>
            <Link className="primary" href="/trees/new">+ New tree</Link>
          </section>
        ) : (
          <>
            <section className="card form">
              <div className="row">
                <Field label="Find a tree or batch" name="target_filter" help="Search by code, species, or farmer name.">
                  <input
                    id="target_filter"
                    value={targetFilter}
                    placeholder="e.g. TREE-001 or Avocado"
                    onChange={(event) => setTargetFilter(event.target.value)}
                  />
                </Field>
                <SelectField label="Tree or batch" name="maintenance_target" value={target} options={filteredChoices} onChange={setTarget} />
              </div>
            </section>

            <div className="row">
              <form className="card form" onSubmit={saveWork}>
                <h2>Log care activity</h2>
                <p className="help">Choose what you did to this tree or batch.</p>
                <div className="maint-activity-grid" role="group" aria-label="Care activity">
                  {CARE_ACTIVITIES.map(([code, title]) => (
                    <button
                      key={code}
                      type="button"
                      className={`maint-activity-chip${activity === code ? " is-active" : ""}`}
                      aria-pressed={activity === code}
                      onClick={() => setActivity(code)}
                    >
                      {title}
                    </button>
                  ))}
                </div>
                <div className="row">
                  <Field label="Activity date" name="work_date">
                    <input id="work_date" type="date" value={workDate} onChange={(event) => setWorkDate(event.target.value)} />
                  </Field>
                  {CARE_AMOUNT_TYPES.has(activity) ? (
                    <Field label="Amount (optional)" name="work_amount" help="e.g. 20 L water or 2 kg compost.">
                      <input id="work_amount" value={workAmount} maxLength={120} placeholder="Optional" onChange={(event) => setWorkAmount(event.target.value)} />
                    </Field>
                  ) : null}
                </div>
                <Field label="Notes (optional)" name="work_notes" help="Describe what was done or anything you noticed.">
                  <textarea id="work_notes" value={workNotes} maxLength={1500} rows={3} onChange={(event) => setWorkNotes(event.target.value)} />
                </Field>
                <button className="primary" type="submit" disabled={savingWork}>
                  {savingWork ? "Saving…" : "Save care activity"}
                </button>
              </form>

              <form className="card form" onSubmit={saveGrowth}>
                <h2>Growth check-in</h2>
                <p className="help">Record height, trunk size, or how many trees in a batch survived.</p>
                <Field label="Measurement date" name="growth_date">
                  <input id="growth_date" type="date" value={growthDate} onChange={(event) => setGrowthDate(event.target.value)} />
                </Field>
                <div className="row">
                  <Field label="Height (m)" name="height_m" help="Optional. e.g. 1.8">
                    <input id="height_m" inputMode="decimal" value={height} placeholder="e.g. 1.8" onChange={(event) => setHeight(event.target.value)} />
                  </Field>
                  <Field label="Trunk diameter (cm)" name="dbh_cm" help="Optional. e.g. 4.5">
                    <input id="dbh_cm" inputMode="decimal" value={dbh} placeholder="e.g. 4.5" onChange={(event) => setDbh(event.target.value)} />
                  </Field>
                </div>
                {isBatchSelected ? (
                  <Field label="Surviving trees in batch" name="survival_count" help="Optional. Whole number of living trees counted in this batch.">
                    <input id="survival_count" inputMode="numeric" value={survivalCount} placeholder="e.g. 24" onChange={(event) => setSurvivalCount(event.target.value)} />
                  </Field>
                ) : null}
                <Field label="Notes (optional)" name="growth_notes">
                  <textarea id="growth_notes" value={growthNotes} maxLength={1500} rows={3} onChange={(event) => setGrowthNotes(event.target.value)} />
                </Field>
                <button className="primary" type="submit" disabled={savingGrowth}>
                  {savingGrowth ? "Saving…" : "Save growth check-in"}
                </button>
              </form>
            </div>
          </>
        )
      ) : null}

      <section className="rec-panel" aria-label="Activity history">
        <div className="rec-panel-head">
          <h2>Activity history</h2>
          <div className="rec-tabs" role="tablist" aria-label="Filter activity history">
            <button type="button" role="tab" aria-selected={feedTab === "all"} className={`rec-tab${feedTab === "all" ? " is-active" : ""}`} onClick={() => setFeedTab("all")}>
              <span>All</span><small>{allFeed.length}</small>
            </button>
            <button type="button" role="tab" aria-selected={feedTab === "maintenance"} className={`rec-tab${feedTab === "maintenance" ? " is-active" : ""}`} onClick={() => setFeedTab("maintenance")}>
              <span>Care activities</span><small>{workRows.length}</small>
            </button>
            <button type="button" role="tab" aria-selected={feedTab === "growth"} className={`rec-tab${feedTab === "growth" ? " is-active" : ""}`} onClick={() => setFeedTab("growth")}>
              <span>Growth</span><small>{growthRows.length}</small>
            </button>
          </div>
        </div>

        <div className="rec-toolbar">
          <div className="rec-search">
            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
              <circle cx="11" cy="11" r="7" />
              <path d="m20 20-3.5-3.5" />
            </svg>
            <input
              aria-label="Search activity history"
              value={feedSearch}
              onChange={(event) => setFeedSearch(event.target.value)}
              placeholder="Search code, activity, or notes"
            />
          </div>
          {feedSearch ? (
            <button type="button" className="secondary rec-btn-sm" onClick={() => setFeedSearch("")}>Clear</button>
          ) : null}
        </div>

        {loading ? <p className="loading">Loading activity…</p> : null}

        {!loading && visibleFeed.length === 0 ? (
          <div className="rec-empty">
            {feedSearch ? "No matching maintenance or growth records." : "No maintenance or growth activities recorded yet."}
          </div>
        ) : null}

        {visibleFeed.length > 0 ? (
          <div className="rec-scroll">
            <div className="rec-list">
              {visibleFeed.map((entry) => (
                <article key={entry.key} className="rec-row">
                  <div className="rec-row-main">
                    <div className="rec-row-info">
                      <div className="rec-row-title">
                        {entry.href ? <Link href={entry.href}>{entry.targetCode}</Link> : <strong>{entry.targetCode}</strong>}
                        <span className="rec-code">{entry.code}</span>
                      </div>
                      <div className="rec-row-meta">
                        <span>{entry.summary}</span>
                        {entry.notes ? <span>{entry.notes}</span> : null}
                      </div>
                    </div>
                    <div className="rec-row-side">
                      <span className="rec-badge is-muted">{entry.badge}</span>
                      {entry.href ? <Link className="secondary rec-btn-sm" href={entry.href}>Open</Link> : null}
                    </div>
                  </div>
                </article>
              ))}
            </div>
          </div>
        ) : null}
      </section>
    </div>
  );
}

export const FieldPage = MaintenancePage;

const USES = [
  { id: "sold", label: "Sold" },
  { id: "personal_consumption", label: "Personal consumption" },
  { id: "stored", label: "Stored" },
  { id: "given_away", label: "Given away" },
  { id: "other", label: "Other" },
];

const HARVEST_STEPS = ["Harvest", "Where it went", "Review and submit"] as const;

type HarvestRecord = {
  id: string;
  public_code: string;
  tree_id: string | null;
  batch_id: string | null;
  target_code: string | null;
  harvested_on: string;
  quantity: number;
  quantity_remaining: number;
  unit: string;
  notes: string | null;
  data_origin: string;
};

type SaleRecord = {
  id: string;
  public_code: string;
  harvest_id: string;
  harvest_code: string | null;
  sold_on: string;
  quantity: number;
  unit: string;
  amount_rwf: number;
  purpose: string;
  buyer_name: string | null;
  notes: string | null;
  data_origin: string;
};

type HarvestFeedRow =
  | { kind: "harvest"; key: string; date: string; code: string; item: HarvestRecord }
  | { kind: "sale"; key: string; date: string; code: string; item: SaleRecord };

function formatShortDate(value: string) {
  return new Date(`${value.slice(0, 10)}T00:00:00`).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

function purposeLabel(purpose: string) {
  return USES.find((item) => item.id === purpose)?.label ?? purpose;
}

export function HarvestPage() {
  const { canWrite, user } = useAuth();
  const { t } = useI18n();
  const [trees, setTrees] = useState<PlantingRecord[]>([]);
  const [target, setTarget] = useState("");
  const [quantity, setQuantity] = useState("10");
  const [unit, setUnit] = useState("kg");
  const [harvestRecords, setHarvestRecords] = useState<HarvestRecord[]>([]);
  const [saleRecords, setSaleRecords] = useState<SaleRecord[]>([]);
  const [filter, setFilter] = useState<"all" | "harvest" | "sale">("all");
  const [query, setQuery] = useState("");
  const [openKey, setOpenKey] = useState<string | null>(null);
  const [purpose, setPurpose] = useState("sold");
  const [saleQuantity, setSaleQuantity] = useState("1");
  const [amount, setAmount] = useState("0");
  const [buyer, setBuyer] = useState("");
  const [useNote, setUseNote] = useState("");
  const [adding, setAdding] = useState(false);
  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [saving, setSaving] = useState(false);
  const [version, setVersion] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const harvestRequest = useRequestId();
  const saleRequest = useRequestId();

  function load() {
    Promise.all([
      api<Page<PlantingRecord>>("/trees?page_size=100"),
      api<Page<PlantingRecord>>("/batches?page_size=100"),
      api<HarvestRecord[]>("/harvests"),
      api<SaleRecord[]>("/sales"),
    ]).then(([treePage, batchPage, harvestList, saleList]) => {
      const planted = [...treePage.items, ...batchPage.items];
      setTrees(planted);
      setTarget((current) => current || (planted[0] ? `${treePage.items.includes(planted[0]) ? "tree" : "batch"}:${planted[0].id}` : ""));
      setHarvestRecords(harvestList);
      setSaleRecords(saleList);
    }).catch((caught: Error) => setError(caught.message));
  }
  useEffect(load, []);

  function harvestProblem() {
    const [kind] = target.split(":");
    const value = Number(quantity);
    if (kind !== "tree" && kind !== "batch") return "Choose a tree or a batch before saving a harvest.";
    if (!Number.isFinite(value) || value <= 0) return "Quantity must be greater than zero.";
    if (unit === "count" && !Number.isInteger(value)) return "Fruit count must be a whole number.";
    return null;
  }

  function destinationProblem() {
    const value = Number(saleQuantity);
    const harvested = Number(quantity);
    if (!Number.isFinite(value) || value <= 0) return "Quantity must be greater than zero.";
    if (unit === "count" && !Number.isInteger(value)) return "Fruit count must be a whole number.";
    if (value > harvested) return `Only ${harvested} ${unit} remain from this harvest.`;
    if (purpose === "sold" && !buyer.trim()) return "Name the market or organization. Do not enter a national ID.";
    const money = Number(amount);
    if (purpose === "sold" && (!Number.isFinite(money) || money < 0)) return "Amount must be zero or a positive number of Rwandan francs.";
    return null;
  }

  function closeForm() {
    setAdding(false);
    setStep(1);
    setError(null);
    document.getElementById("main")?.scrollIntoView({ block: "start" });
  }

  function goTo(next: 1 | 2 | 3) {
    setStep(next);
    setError(null);
    document.getElementById("main")?.scrollIntoView({ block: "start" });
  }

  async function submit() {
    const problem = harvestProblem() ?? destinationProblem();
    if (problem) {
      setError(problem);
      return;
    }
    const [kind, id] = target.split(":");
    setSaving(true);
    setError(null);
    try {
      const created = await api<{ id: string; public_code: string }>("/harvests", {
        method: "POST",
        body: JSON.stringify({
          tree_id: kind === "tree" ? id : null,
          batch_id: kind === "batch" ? id : null,
          harvested_on: todayInput(),
          quantity: Number(quantity),
          unit,
          client_request_id: harvestRequest.current(),
        }),
      });
      const useRecord = await api<{ public_code: string }>("/sales", {
        method: "POST",
        body: JSON.stringify({
          harvest_id: created.id,
          sold_on: todayInput(),
          quantity: Number(saleQuantity),
          purpose,
          amount_rwf: purpose === "sold" ? Number(amount) : 0,
          buyer_name: purpose === "sold" ? buyer.trim() : null,
          notes: purpose === "sold" ? null : useNote.trim() || null,
          client_request_id: saleRequest.current(),
        }),
      });
      setNotice(`${created.public_code} and ${useRecord.public_code} are saved.`);
      harvestRequest.rotate();
      saleRequest.rotate();
      setQuantity("10");
      setUnit("kg");
      setPurpose("sold");
      setSaleQuantity("1");
      setAmount("0");
      setBuyer("");
      setUseNote("");
      setAdding(false);
      setStep(1);
      setVersion((value) => value + 1);
      load();
    } catch (caught) {
      setError(message(caught));
    } finally {
      setSaving(false);
    }
  }

  const harvests = harvestRecords.map((item) => ({
    id: item.id,
    label: `${item.public_code} · ${item.quantity_remaining} ${item.unit} left`,
  }));
  const choices = trees.map((item) => ({
    id: `${item.public_code.startsWith("BATCH") ? "batch" : "tree"}:${item.id}`,
    label: `${item.public_code} · ${item.species_common_name}`,
  }));
  const targetLabel = choices.find((item) => item.id === target)?.label ?? "Not chosen";
  const useLabel = purposeLabel(purpose);
  const unitLabel = unit === "kg" ? "Kilograms" : "Fruit count";
  const totalRevenueRwf = saleRecords.reduce((sum, item) => sum + (item.amount_rwf || 0), 0);

  const feedRows: HarvestFeedRow[] = [
    ...harvestRecords.map((item): HarvestFeedRow => ({
      kind: "harvest",
      key: `harvest-${item.id}`,
      date: item.harvested_on,
      code: item.public_code,
      item,
    })),
    ...saleRecords.map((item): HarvestFeedRow => ({
      kind: "sale",
      key: `sale-${item.id}`,
      date: item.sold_on,
      code: item.public_code,
      item,
    })),
  ].sort((left, right) => right.date.localeCompare(left.date));

  const trimmedQuery = query.trim().toLowerCase();
  const visibleRows = feedRows.filter((row) => {
    if (filter !== "all" && row.kind !== filter) return false;
    if (!trimmedQuery) return true;
    const haystack = row.kind === "harvest"
      ? [row.code, row.item.target_code, row.item.unit, row.item.notes]
      : [row.code, row.item.harvest_code, row.item.buyer_name, purposeLabel(row.item.purpose), row.item.notes];
    return haystack.some((part) => part?.toLowerCase().includes(trimmedQuery));
  });

  const canSeeBuyerRequests = user?.role === "farmer" || user?.role === "field_officer";

  return (
    <div className="page rec-page">
      <header className="rec-hero">
        <div className="rec-hero-copy">
          <span className="rec-eyebrow">{t("harvest.totals")}</span>
          <h1>{t("harvest.title")}</h1>
        </div>
        <div className="rec-hero-actions">
          <div className="rec-kpis" aria-label={t("harvest.totals")}>
            <div className="rec-kpi">
              <span>{t("harvest.harvested")}</span>
              <strong>{harvestRecords.length}</strong>
            </div>
            <div className="rec-kpi">
              <span>{t("harvest.sold")}</span>
              <strong>{saleRecords.length}</strong>
            </div>
            <div className="rec-kpi">
              <span>{t("harvest.revenue")} (RWF)</span>
              <strong>{totalRevenueRwf.toLocaleString("en-GB")}</strong>
            </div>
          </div>
          {canWrite ? (
            <button
              className="primary"
              type="button"
              aria-expanded={adding}
              onClick={() => {
                if (adding) closeForm();
                else {
                  setAdding(true);
                  goTo(1);
                }
              }}
            >
              {t("harvest.add")}
            </button>
          ) : null}
        </div>
      </header>
      {notice ? <Banner tone="success">{notice}</Banner> : null}
      {error ? <Banner tone="error">{error}</Banner> : null}
      {canWrite && adding ? (
        <div className="farmer-add">
          <RegistrationProgress step={step} steps={HARVEST_STEPS} heading="h2" />
          {step === 1 ? (
            <form className="card form" onSubmit={(event) => { event.preventDefault(); const problem = harvestProblem(); setError(problem); if (!problem) goTo(2); }}>
              <h2 className="farmer-add-title">Harvest</h2>
              <SelectField label="Tree or batch" name="harvest_target" value={target} options={choices} onChange={setTarget} />
              <div className="row">
                <Field label="Quantity" name="harvest_quantity"><input id="harvest_quantity" value={quantity} onChange={(event) => setQuantity(event.target.value)} /></Field>
                <Field label="Unit" name="unit">
                  <select id="unit" value={unit} onChange={(event) => setUnit(event.target.value)}>
                    <option value="kg">Kilograms</option>
                    <option value="count">Fruit count</option>
                  </select>
                </Field>
              </div>
              <div className="actions">
                <button className="primary" type="submit">Continue</button>
                <button className="secondary" type="button" onClick={closeForm}>Cancel</button>
              </div>
            </form>
          ) : null}
          {step === 2 ? (
            <form className="card form" onSubmit={(event) => { event.preventDefault(); const problem = destinationProblem(); setError(problem); if (!problem) goTo(3); }}>
              <h2 className="farmer-add-title">Where it went</h2>
              <Field label="Harvest" name="harvest_preview">
                <input id="harvest_preview" value={`${targetLabel} · ${quantity} ${unit}`} readOnly />
              </Field>
              <Field label="Use" name="purpose">
                <select id="purpose" value={purpose} onChange={(event) => setPurpose(event.target.value)}>
                  {USES.map((choice) => <option key={choice.id} value={choice.id}>{choice.label}</option>)}
                </select>
              </Field>
              <Field label="Quantity" name="sale_quantity"><input id="sale_quantity" value={saleQuantity} onChange={(event) => setSaleQuantity(event.target.value)} /></Field>
              {purpose === "sold" ? (
                <>
                  <Field label="Amount in RWF" name="amount_rwf"><input id="amount_rwf" value={amount} onChange={(event) => setAmount(event.target.value)} /></Field>
                  <Field label="Buyer" name="buyer_name" help="Market or organization name. Do not enter a national ID.">
                    <input id="buyer_name" value={buyer} onChange={(event) => setBuyer(event.target.value)} required />
                  </Field>
                </>
              ) : (
                <Field label="Note" name="use_note" help="Optional. Do not enter a national ID.">
                  <input id="use_note" value={useNote} onChange={(event) => setUseNote(event.target.value)} />
                </Field>
              )}
              <div className="actions">
                <button className="primary" type="submit">Continue</button>
                <button className="secondary" type="button" onClick={() => goTo(1)}>Back</button>
                <button className="secondary" type="button" onClick={closeForm}>Cancel</button>
              </div>
            </form>
          ) : null}
          {step === 3 ? (
            <section className="card">
              <h2 className="farmer-add-title">Review</h2>
              <h3>Harvest</h3>
              <dl className="review-list">
                <div><dt>Tree or batch</dt><dd>{targetLabel}</dd></div>
                <div><dt>Quantity</dt><dd>{quantity}</dd></div>
                <div><dt>Unit</dt><dd>{unitLabel}</dd></div>
              </dl>
              <h3>Where it went</h3>
              <dl className="review-list">
                <div><dt>Harvest</dt><dd>{targetLabel} · {quantity} {unit}</dd></div>
                <div><dt>Use</dt><dd>{useLabel}</dd></div>
                <div><dt>Quantity</dt><dd>{saleQuantity}</dd></div>
                {purpose === "sold" ? (
                  <>
                    <div><dt>Amount in RWF</dt><dd>{amount}</dd></div>
                    <div><dt>Buyer</dt><dd>{buyer.trim()}</dd></div>
                  </>
                ) : (
                  <div><dt>Note</dt><dd>{useNote.trim() || "Not recorded"}</dd></div>
                )}
              </dl>
              <div className="actions">
                <button className="primary" type="button" onClick={() => void submit()} disabled={saving}>{saving ? "Saving…" : "Submit"}</button>
                <button className="secondary" type="button" onClick={() => goTo(2)} disabled={saving}>Back</button>
                <button className="secondary" type="button" onClick={closeForm} disabled={saving}>Cancel</button>
              </div>
            </section>
          ) : null}
        </div>
      ) : (
        <>
          <div className={canSeeBuyerRequests || user?.role === "field_officer" ? "rec-grid-2" : undefined}>
            <section className="rec-panel" aria-label={t("harvest.history")}>
              <div className="rec-panel-head">
                <h2>{t("harvest.history")}</h2>
                <span className="rec-badge is-muted">{visibleRows.length}</span>
              </div>
              <div className="rec-toolbar">
                <div className="rec-search">
                  <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
                    <circle cx="11" cy="11" r="8" />
                    <path d="m21 21-4.3-4.3" />
                  </svg>
                  <input
                    type="search"
                    aria-label="Filter harvest and sale records"
                    placeholder="Filter by code, tree, buyer…"
                    value={query}
                    onChange={(event) => setQuery(event.target.value)}
                  />
                </div>
                <select
                  className="rec-select"
                  aria-label="Record type"
                  value={filter}
                  onChange={(event) => setFilter(event.target.value as "all" | "harvest" | "sale")}
                >
                  <option value="all">All ({feedRows.length})</option>
                  <option value="harvest">Harvests ({harvestRecords.length})</option>
                  <option value="sale">Sales &amp; uses ({saleRecords.length})</option>
                </select>
                {filter !== "all" || query.trim() !== "" ? (
                  <button
                    type="button"
                    className="secondary rec-btn-sm"
                    onClick={() => {
                      setFilter("all");
                      setQuery("");
                    }}
                  >
                    {t("records.clear")}
                  </button>
                ) : null}
              </div>
              {visibleRows.length === 0 ? (
                <div className="rec-empty">No harvest or sale records match this view.</div>
              ) : (
                <div className="rec-scroll">
                  <div className="rec-list">
                    {visibleRows.map((row) => {
                      const isOpen = openKey === row.key;
                      if (row.kind === "harvest") {
                        const { item } = row;
                        const remainingTone = item.quantity_remaining > 0 ? " is-amber" : "";
                        return (
                          <article key={row.key} className={`rec-row${isOpen ? " is-open" : ""}`}>
                            <div className="rec-row-main">
                              <div className="rec-row-info">
                                <div className="rec-row-title">
                                  <strong>{item.quantity} {item.unit}</strong>
                                  <span className="rec-code">{item.public_code}</span>
                                </div>
                                <div className="rec-row-meta">
                                  <span>{item.target_code ?? "Tree / batch"}</span>
                                  <span>{formatShortDate(item.harvested_on)}</span>
                                </div>
                              </div>
                              <div className="rec-row-side">
                                <span className={`rec-badge${remainingTone}`}>
                                  {item.quantity_remaining > 0 ? `${item.quantity_remaining} ${item.unit} left` : "Allocated"}
                                </span>
                                <button
                                  type="button"
                                  className="secondary rec-btn-sm"
                                  aria-expanded={isOpen}
                                  onClick={() => setOpenKey(isOpen ? null : row.key)}
                                >
                                  {isOpen ? t("discover.hideDetails") : t("discover.details")}
                                </button>
                              </div>
                            </div>
                            {isOpen ? (
                              <div className="rec-drawer">
                                <div className="rec-drawer-item"><span>Source</span><strong>{item.target_code ?? "—"}</strong></div>
                                <div className="rec-drawer-item"><span>Harvested</span><strong>{item.quantity} {item.unit}</strong></div>
                                <div className="rec-drawer-item"><span>Remaining</span><strong>{item.quantity_remaining} {item.unit}</strong></div>
                                <div className="rec-drawer-item"><span>Date</span><strong>{formatShortDate(item.harvested_on)}</strong></div>
                                {item.notes ? <div className="rec-drawer-item"><span>Notes</span><strong>{item.notes}</strong></div> : null}
                              </div>
                            ) : null}
                          </article>
                        );
                      }
                      const { item } = row;
                      const isSold = item.purpose === "sold";
                      return (
                        <article key={row.key} className={`rec-row${isOpen ? " is-open" : ""}`}>
                          <div className="rec-row-main">
                            <div className="rec-row-info">
                              <div className="rec-row-title">
                                <strong>{item.quantity} {item.unit} · {purposeLabel(item.purpose)}</strong>
                                <span className="rec-code">{item.public_code}</span>
                              </div>
                              <div className="rec-row-meta">
                                <span>{item.buyer_name ?? item.harvest_code ?? "Recorded use"}</span>
                                <span>{formatShortDate(item.sold_on)}</span>
                              </div>
                            </div>
                            <div className="rec-row-side">
                              <span className={`rec-badge${isSold ? "" : " is-muted"}`}>
                                {isSold ? `${item.amount_rwf.toLocaleString("en-GB")} RWF` : purposeLabel(item.purpose)}
                              </span>
                              <button
                                type="button"
                                className="secondary rec-btn-sm"
                                aria-expanded={isOpen}
                                onClick={() => setOpenKey(isOpen ? null : row.key)}
                              >
                                {isOpen ? t("discover.hideDetails") : t("discover.details")}
                              </button>
                            </div>
                          </div>
                          {isOpen ? (
                            <div className="rec-drawer">
                              <div className="rec-drawer-item"><span>Harvest</span><strong>{item.harvest_code ?? "—"}</strong></div>
                              <div className="rec-drawer-item"><span>Use</span><strong>{purposeLabel(item.purpose)}</strong></div>
                              <div className="rec-drawer-item"><span>Quantity</span><strong>{item.quantity} {item.unit}</strong></div>
                              <div className="rec-drawer-item"><span>Amount</span><strong>{item.amount_rwf.toLocaleString("en-GB")} RWF</strong></div>
                              {item.buyer_name ? <div className="rec-drawer-item"><span>Buyer</span><strong>{item.buyer_name}</strong></div> : null}
                              {item.notes ? <div className="rec-drawer-item"><span>Notes</span><strong>{item.notes}</strong></div> : null}
                            </div>
                          ) : null}
                        </article>
                      );
                    })}
                  </div>
                </div>
              )}
            </section>
            {canSeeBuyerRequests || user?.role === "field_officer" ? (
              <div className="rec-page">
                {canSeeBuyerRequests ? (
                  <section className="rec-panel" aria-label="Buyer interest">
                    <div className="rec-panel-head">
                      <h2>{t("discover.buyerTitle")}</h2>
                    </div>
                    <BuyerRequests refreshKey={version} />
                  </section>
                ) : null}
                {user?.role === "field_officer" ? <HarvestNotices refreshKey={version} /> : null}
              </div>
            ) : null}
          </div>
          <HarvestForecast refreshKey={version} part="detail" />
          <HarvestSummary refreshKey={version} />
          <HarvestFeedback refreshKey={version} harvests={harvests} />
        </>
      )}
    </div>
  );
}

export function AnalyticsPage() {
  return <DashboardView mode="report" />;
}
