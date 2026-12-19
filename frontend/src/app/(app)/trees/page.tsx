"use client";

import { Suspense } from "react";
import { PlantingList } from "@/components/planting";

export default function TreesPage() {
  return (
    <Suspense fallback={<p className="loading">Loading records…</p>}>
      <PlantingList mode="tree" />
    </Suspense>
  );
}
