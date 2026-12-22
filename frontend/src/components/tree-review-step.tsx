"use client";

import Image from "next/image";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { Banner } from "@/components/AppShell";
import { distributionName } from "@/components/forests";
import { ApiError, api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { label as formatLabel } from "@/lib/labels";
import { choiceLabel, plantingMethods, soilTypes, terrains, waterSources, yesNoUnknown } from "@/lib/planting-choices";
import { clearDraft, readDraft, type TreeDraft } from "@/lib/tree-draft";
import type { Farmer, Species } from "@/lib/types";
import { newRequestId, optionalNumber } from "@/lib/validation";

const origins: Record<string, string> = {
  nursery: "Registered nursery",
  farmer: "Farmer-produced",
  natural: "Natural regeneration",
  other: "Other",
};

const propagation: Record<string, string> = {
  seed: "Seed",
  cutting: "Cutting",
  grafting: "Grafting",
  air_layering: "Air layering",
  other: "Other",
  unknown: "Unknown",
};

const forestStatuses: Record<string, string> = {
  surviving: "Healthy",
  stressed: "Needs attention",
  dead: "Dead",
  unknown: "Not assessed",
};

function shown(value: string) {
  return value.trim() || "Not recorded";
}

export function TreeReviewStep({
  onBack,
  onCancel,
  photoUrl,
}: {
  onBack: () => void;
  onCancel?: () => void;
  photoUrl: string | null;
}) {
  const router = useRouter();
  const { user } = useAuth();
  const requestId = useRef(newRequestId());
  const [draft, setDraft] = useState<TreeDraft | null>(null);
  const [farmerName, setFarmerName] = useState("No named farmer");
  const [species, setSpecies] = useState<Species | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    const current = readDraft();
    setDraft(current);
    if (user?.role === "farmer") {
      setFarmerName(user.full_name);
    } else if (current.farmer_id) {
      api<Farmer[]>(`/farmers`).then((rows) => {
        const farmer = rows.find((item) => item.id === current.farmer_id);
        setFarmerName(farmer?.display_name ?? "Farmer on the list");
      }).catch(() => undefined);
    }
    if (current.species_id) {
      api<Species[]>("/species").then((rows) => {
        setSpecies(rows.find((item) => item.id === current.species_id) ?? null);
      }).catch(() => undefined);
    }
  }, [user]);

  async function submit() {
    if (!draft?.species_id || !species) {
      setError("Choose a species before submitting.");
      return;
    }

    if (draft.planting_kind === "forest") {
      const count = Number(draft.estimated_trees);
      if (draft.forest_name.trim().length < 2 || !Number.isInteger(count) || count < 1) {
        setError("Add a forest name and estimated tree count before submitting.");
        return;
      }
      if (!draft.forest_boundary || draft.forest_boundary.length < 3) {
        setError("Draw at least three corners for the forest boundary before submitting.");
        return;
      }
      setSaving(true);
      setError(null);
      try {
        const saved = await api<{ id: string }>("/forests", {
          method: "POST",
          body: JSON.stringify({
            name: draft.forest_name.trim(),
            species_id: draft.species_id,
            estimated_trees: count,
            distribution: draft.forest_distribution || "mixed",
            status: draft.forest_status || "unknown",
            description: draft.forest_description.trim() || null,
            province: draft.province.trim() || null,
            district: draft.district.trim() || null,
            boundary: draft.forest_boundary.map(([latitude, longitude]) => ({ latitude, longitude })),
            client_request_id: requestId.current,
          }),
        });
        clearDraft();
        router.push(`/forests/${saved.id}`);
      } catch (caught) {
        setError(caught instanceof ApiError ? caught.message : "The forest could not be saved.");
        setSaving(false);
      }
      return;
    }

    if (!draft.planting_date || !draft.planting_method) {
      setError("Add the planting date and method before submitting.");
      return;
    }
    if (draft.planting_kind === "batch") {
      const qty = Number(draft.quantity);
      if (!Number.isInteger(qty) || qty < 1 || qty > 100000) {
        setError("Enter a valid batch quantity before submitting.");
        return;
      }
    }

    setSaving(true);
    setError(null);
    const sharedPayload: Record<string, unknown> = {
      species_id: draft.species_id,
      category: draft.category || species.category,
      farmer_id: draft.farmer_id,
      province: draft.province.trim() || null,
      district: draft.district.trim() || null,
      sector: draft.sector.trim() || null,
      cell: draft.cell.trim() || null,
      village: draft.village.trim() || null,
      isibo: draft.isibo.trim() || null,
      household: draft.household.trim() || null,
      planting_date: draft.planting_date,
      planting_date_approximate: draft.planting_date_approximate,
      planting_method: draft.planting_method,
      planting_method_note: draft.planting_method === "other" ? draft.planting_method_note : null,
      soil_type: draft.soil_type || null,
      terrain: draft.terrain || null,
      water_availability: draft.water_availability || null,
      spacing: draft.spacing.trim() || null,
      fertilizer_applied: draft.fertilizer_applied || null,
      mulching_applied: draft.mulching_applied || null,
      watering_provided: draft.watering_provided || null,
      notes: draft.planting_notes.trim() || null,
      latitude: optionalNumber(draft.latitude),
      longitude: optionalNumber(draft.longitude),
      client_request_id: requestId.current,
    };

    try {
      if (draft.planting_kind === "batch") {
        const saved = await api<{ id: string }>("/batches", {
          method: "POST",
          body: JSON.stringify({
            ...sharedPayload,
            quantity: Number(draft.quantity),
          }),
        });
        clearDraft();
        router.push(`/batches/${saved.id}?created=1`);
      } else {
        const saved = await api<{ id: string }>("/trees", {
          method: "POST",
          body: JSON.stringify(sharedPayload),
        });
        clearDraft();
        router.push(`/trees/${saved.id}?created=1`);
      }
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "The record could not be saved.");
      setSaving(false);
    }
  }

  if (!draft) return null;

  const isForest = draft.planting_kind === "forest";
  const plantingLabel = draft.planting_kind === "forest"
    ? "Forest / tree stand"
    : draft.planting_kind === "batch"
      ? `Batch (${draft.quantity || "?"} trees)`
      : "Single tree";

  const rows: [string, string][] = isForest
    ? [
        ["Planting type", plantingLabel],
        ["Farmer", farmerName],
        ["Forest / stand name", shown(draft.forest_name)],
        ["Main species", species ? `${species.common_name} (${species.scientific_name})` : "Not recorded"],
        ["Estimated trees", shown(draft.estimated_trees)],
        ["Distribution", distributionName(draft.forest_distribution || "mixed")],
        ["Condition", forestStatuses[draft.forest_status] ?? "Not assessed"],
        ["Place", [draft.province, draft.district].filter(Boolean).join(", ") || "Not recorded"],
        ["Boundary corners", `${draft.forest_boundary?.length ?? 0} points`],
        ["Description", shown(draft.forest_description)],
      ]
    : [
        ["Planting type", plantingLabel],
        ["Farmer", farmerName],
        ["Species", species ? `${species.common_name} (${species.scientific_name})` : "Not recorded"],
        ["Local name", species?.local_name || "Not recorded"],
        ["Purpose / category", formatLabel(draft.category || species?.category || "fruit")],
        ["Seedling origin", origins[draft.seedling_origin] ?? "Not recorded"],
        ["Propagation method", propagation[draft.propagation_method] ?? "Not recorded"],
        ["Seedling condition", shown(draft.seedling_condition)],
        ["Latitude", shown(draft.latitude)],
        ["Longitude", shown(draft.longitude)],
        ["Planting date", draft.planting_date_approximate ? `${draft.planting_date} (approximate)` : draft.planting_date],
        ["Planting method", draft.planting_method === "other" ? draft.planting_method_note : choiceLabel(plantingMethods, draft.planting_method)],
        ["Soil type", draft.soil_type ? choiceLabel(soilTypes, draft.soil_type) : "Not recorded"],
        ["Terrain / slope", draft.terrain ? choiceLabel(terrains, draft.terrain) : "Not recorded"],
        ["Water availability", draft.water_availability ? choiceLabel(waterSources, draft.water_availability) : "Not recorded"],
        ["Spacing", shown(draft.spacing)],
        ["Fertilizer or manure", draft.fertilizer_applied ? choiceLabel(yesNoUnknown, draft.fertilizer_applied) : "Not recorded"],
        ["Mulching", draft.mulching_applied ? choiceLabel(yesNoUnknown, draft.mulching_applied) : "Not recorded"],
        ["Watering", draft.watering_provided ? choiceLabel(yesNoUnknown, draft.watering_provided) : "Not recorded"],
        ["Notes", shown(draft.planting_notes)],
      ];

  return (
    <>
      {error ? <Banner tone="error">{error}</Banner> : null}
      <section className="card">
        <h2>Review</h2>
        <dl className="review-list">
          {rows.map(([label, value]) => (
            <div key={label}>
              <dt>{label}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
        {photoUrl ? <Image className="review-photo" src={photoUrl} alt="Planting photo" width={360} height={240} unoptimized /> : <p className="help">No planting photo.</p>}
        <p className="help">Monitoring is recorded later, after this planting is registered.</p>
        <div className="actions">
          <button className="secondary" type="button" onClick={onBack}>Back</button>
          {onCancel ? <button className="secondary" type="button" onClick={onCancel} disabled={saving}>Cancel</button> : null}
          <button className="primary" type="button" onClick={() => void submit()} disabled={saving}>{saving ? "Saving…" : "Submit"}</button>
        </div>
      </section>
    </>
  );
}
