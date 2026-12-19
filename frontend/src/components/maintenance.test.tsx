import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MaintenancePage } from "@/components/operations";

const apiMock = vi.fn();

vi.mock("@/lib/auth", () => ({
  useAuth: () => ({ canWrite: true, user: { id: "farmer-1", full_name: "Amina Farmer", role: "farmer" } }),
}));

vi.mock("@/lib/api", () => ({
  ApiError: class ApiError extends Error {},
  api: (...args: unknown[]) => apiMock(...args),
}));

beforeEach(() => {
  apiMock.mockReset();
  apiMock.mockImplementation(async (path: string, options?: { method?: string }) => {
    if (options?.method === "POST") {
      return { public_code: path === "/maintenance" ? "WORK-001" : "GROW-001" };
    }
    if (path.startsWith("/trees")) {
      return {
        items: [
          { id: "tree-1", public_code: "TREE-001", species_common_name: "Avocado", quantity: 1, farmer_name: "Amina Farmer" },
        ],
        total: 1,
        page: 1,
        page_size: 100,
      };
    }
    if (path.startsWith("/batches")) {
      return {
        items: [
          { id: "batch-1", public_code: "BATCH-001", species_common_name: "Mango", quantity: 25, farmer_name: "Amina Farmer" },
        ],
        total: 1,
        page: 1,
        page_size: 100,
      };
    }
    return [];
  });
});

afterEach(cleanup);

describe("MaintenancePage", () => {
  it("lets a farmer log fertilizer care activity with amount and notes", async () => {
    const user = userEvent.setup();
    render(<MaintenancePage />);

    await screen.findByRole("button", { name: "Fertilizer / Manure" });
    await user.click(screen.getByRole("button", { name: "Fertilizer / Manure" }));
    await user.type(screen.getByLabelText(/Amount \(optional\)/i), "2 kg compost");
    await user.type(screen.getByLabelText(/^Notes \(optional\)$/i, { selector: "#work_notes" }), "Applied around base");
    await user.click(screen.getByRole("button", { name: "Save care activity" }));

    expect(await screen.findByText(/Fertilizer \/ Manure saved \(WORK-001\)/i)).toBeInTheDocument();
    const postCall = apiMock.mock.calls.find(([path, opts]) => path === "/maintenance" && (opts as { method?: string })?.method === "POST");
    expect(postCall).toBeTruthy();
    const body = JSON.parse((postCall?.[1] as { body: string }).body);
    expect(body.tree_id).toBe("tree-1");
    expect(body.activity_type).toBe("fertilizer");
    expect(body.notes).toContain("Amount: 2 kg compost");
    expect(body.notes).toContain("Applied around base");
  });

  it("shows surviving tree count when a batch is selected and saves growth check-in", async () => {
    const user = userEvent.setup();
    render(<MaintenancePage />);

    const select = await screen.findByLabelText("Tree or batch");
    await user.selectOptions(select, "batch:batch-1");
    expect(screen.getByLabelText(/Surviving trees in batch/i)).toBeInTheDocument();

    await user.type(screen.getByLabelText(/Height \(m\)/i), "1.6");
    await user.type(screen.getByLabelText(/Surviving trees in batch/i), "23");
    await user.click(screen.getByRole("button", { name: "Save growth check-in" }));

    expect(await screen.findByText(/Growth check-in saved \(GROW-001\)/i)).toBeInTheDocument();
    const postCall = apiMock.mock.calls.find(([path, opts]) => path === "/growth" && (opts as { method?: string })?.method === "POST");
    expect(postCall).toBeTruthy();
    const body = JSON.parse((postCall?.[1] as { body: string }).body);
    expect(body.batch_id).toBe("batch-1");
    expect(body.height_m).toBe(1.6);
    expect(body.survival_count).toBe(23);
  });
});
