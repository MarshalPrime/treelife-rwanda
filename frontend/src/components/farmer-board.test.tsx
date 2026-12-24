import { useState, type ReactNode } from "react";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { FarmerBoard } from "@/components/farmer-board";
import type { Farmer } from "@/lib/types";

afterEach(cleanup);

vi.mock("next/link", () => ({
  default: ({ children, href }: { children: ReactNode; href: string }) => <a href={href}>{children}</a>,
}));

function Harness({
  farmers,
  isAdmin = false,
  initialAgent = "",
}: {
  farmers: Farmer[];
  isAdmin?: boolean;
  initialAgent?: string;
}) {
  const [selectedId, setSelectedId] = useState("");
  return (
    <FarmerBoard
      farmers={farmers}
      selectedId={selectedId}
      onSelect={setSelectedId}
      isAdmin={isAdmin}
      initialAgent={initialAgent}
    />
  );
}

const farmer: Farmer = {
  id: "farmer-1",
  public_code: "FARM-1",
  display_name: "Aline",
  organization_id: null,
  organization_name: null,
  province: "Eastern",
  district: "Bugesera",
  sector: "Nyamata",
  cell: null,
  village: "Kanazi",
  isibo: null,
  household: null,
  phone: "0700000000",
  notes: null,
  data_origin: "field_entry",
  registered_by: "officer",
  registered_by_name: "Field Officer",
  registered_at: "2026-05-01T00:00:00Z",
  site_count: 1,
  tree_count: 2,
  has_login: false,
  trees: [
    { id: "tree-1", public_code: "TREE-1", species_common_name: "Mango", planting_date: "2026-05-02", status: "surviving", has_coordinates: true },
    { id: "tree-2", public_code: "TREE-2", species_common_name: "Mango", planting_date: "2026-05-03", status: "stressed", has_coordinates: false },
  ],
};

describe("farmer list", () => {
  it("shows the farmers an officer registered and opens one household", async () => {
    const user = userEvent.setup();
    render(<Harness farmers={[farmer]} />);
    expect(screen.getByRole("table", { name: "Farmers you registered" })).toBeInTheDocument();
    expect(screen.getByRole("row", { name: /Aline/ })).toHaveTextContent("2");
    await user.click(screen.getByRole("button", { name: /Aline/ }));
    expect(screen.getByText(/Phone: 0700000000/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /TREE-1/ })).toHaveAttribute("href", "/trees/tree-1");
    expect(screen.getAllByText("Needs a visit").length).toBeGreaterThan(0);
  });

  it("lets admin see agent-registered and self-registered farmers and filter by source", async () => {
    const user = userEvent.setup();
    const selfFarmer: Farmer = {
      ...farmer,
      id: "farmer-self",
      public_code: "FARM-2",
      display_name: "Jean Self",
      species_name: "Avocado",
      variety_name: "Hass",
      healthy_tree_count: 50,
      registered_by: "user-self",
      registered_by_name: "Jean Self",
      registered_by_role: "farmer",
      self_registered: true,
      has_login: true,
      tree_count: 0,
      trees: [],
    };
    render(<Harness farmers={[farmer, selfFarmer]} isAdmin />);
    expect(screen.getByRole("table", { name: "All registered farmers" })).toBeInTheDocument();
    expect(screen.getByRole("row", { name: /Aline/ })).toHaveTextContent("Field Officer");
    expect(screen.getByRole("row", { name: /Jean Self/ })).toHaveTextContent("Self-registered");
    expect(screen.getByRole("row", { name: /Jean Self/ })).toHaveTextContent("Avocado · Hass");

    await user.selectOptions(screen.getByLabelText("Registered by"), "__self__");
    expect(screen.queryByRole("row", { name: /Aline/ })).not.toBeInTheDocument();
    expect(screen.getByRole("row", { name: /Jean Self/ })).toBeInTheDocument();
  });

  it("includes forest and batch trees in farmer totals", () => {
    const forestFarmer: Farmer = {
      ...farmer,
      id: "farmer-forest",
      public_code: "FARM-3",
      display_name: "Rwankuba Owner",
      tree_count: 2,
      batch_trees: 50,
      forest_trees: 10000,
      total_trees: 10052,
    };
    render(<Harness farmers={[forestFarmer]} isAdmin />);
    expect(screen.getByRole("row", { name: /Rwankuba Owner/ })).toHaveTextContent("10,052");
    expect(screen.getByRole("row", { name: /Rwankuba Owner/ })).toHaveTextContent("10,000 in forests");
    expect(screen.getByText(/10,000 trees in forest stands/)).toBeInTheDocument();
  });
});
