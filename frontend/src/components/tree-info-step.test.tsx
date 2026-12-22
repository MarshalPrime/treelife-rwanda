import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { TreeInfoStep } from "@/components/tree-info-step";
import { clearDraft, readDraft } from "@/lib/tree-draft";

vi.mock("@/lib/auth", () => ({
  useAuth: () => ({ user: { id: "officer-1", full_name: "Field Officer", role: "field_officer" } }),
}));

vi.mock("@/lib/api", () => ({
  api: vi.fn(async (path: string) => {
    if (path.startsWith("/species")) {
      return [
        {
          id: "sp-1",
          common_name: "Avocado",
          scientific_name: "Persea americana",
          local_name: "Avoka",
          category: "fruit",
          varieties: [],
        },
      ];
    }
    if (path.startsWith("/sites")) return { items: [] };
    return [];
  }),
}));

beforeEach(() => {
  clearDraft();
});

afterEach(cleanup);

describe("TreeInfoStep planting assessment", () => {
  it("asks what is being planted and saves batch details without requiring a site", async () => {
    const user = userEvent.setup();
    const onContinue = vi.fn();
    render(<TreeInfoStep onContinue={onContinue} />);

    expect(screen.getByText("What are you planting?")).toBeInTheDocument();
    await user.click(screen.getByRole("radio", { name: /Batch of trees/i }));
    await user.type(screen.getByLabelText(/Number of trees in this batch/i), "40");

    await user.click(screen.getByLabelText("Tree species"));
    await user.click(await screen.findByRole("button", { name: /Avocado/i }));
    await user.click(screen.getByRole("radio", { name: /Natural regeneration/i }));
    await user.click(screen.getByRole("button", { name: "Save and continue" }));

    expect(onContinue).toHaveBeenCalledTimes(1);
    const draft = readDraft();
    expect(draft.planting_kind).toBe("batch");
    expect(draft.quantity).toBe("40");
    expect(draft.species_id).toBe("sp-1");
  });

  it("supports selecting Forest / tree stand inside + New tree", async () => {
    const user = userEvent.setup();
    const onContinue = vi.fn();
    render(<TreeInfoStep onContinue={onContinue} />);

    await user.click(screen.getByRole("radio", { name: /Forest \/ tree stand/i }));
    await user.type(screen.getByLabelText(/Forest or stand name/i), "Huye Ridge Stand");
    await user.type(screen.getByLabelText(/Estimated trees/i), "300");

    await user.click(screen.getByLabelText("Main tree species"));
    await user.click(await screen.findByRole("button", { name: /Avocado/i }));
    await user.click(screen.getByRole("button", { name: "Save and continue" }));

    expect(onContinue).toHaveBeenCalledTimes(1);
    const draft = readDraft();
    expect(draft.planting_kind).toBe("forest");
    expect(draft.forest_name).toBe("Huye Ridge Stand");
    expect(draft.estimated_trees).toBe("300");
  });

  it("shows a Cancel button beside Save and continue when onCancel is provided", async () => {
    const user = userEvent.setup();
    const onCancel = vi.fn();
    render(<TreeInfoStep onContinue={vi.fn()} onCancel={onCancel} />);

    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onCancel).toHaveBeenCalledTimes(1);
  });
});
