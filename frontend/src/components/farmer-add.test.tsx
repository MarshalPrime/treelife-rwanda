import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FarmersPage } from "@/components/operations";

const apiMock = vi.fn();
const apiUploadMock = vi.fn();

vi.mock("@/lib/auth", () => ({
  useAuth: () => ({ canWrite: true, user: { id: "officer-1", full_name: "Field Officer", role: "field_officer" } }),
}));

vi.mock("@/lib/api", () => ({
  ApiError: class ApiError extends Error {},
  api: (...args: unknown[]) => apiMock(...args),
  apiUpload: (...args: unknown[]) => apiUploadMock(...args),
  apiFile: vi.fn(),
}));

beforeEach(() => {
  apiMock.mockReset();
  apiUploadMock.mockReset();
  apiMock.mockImplementation(async (path: string, options?: { method?: string }) => {
    if (path === "/farmers" && options?.method === "POST") {
      return {
        id: "farmer-new",
        public_code: "FARM-001",
        display_name: "Bugesera Co-op",
        supplier_type: "cooperative",
        species_name: "Avocado",
        variety_name: "Hass",
        area_hectares: 3.5,
        healthy_tree_count: 10000,
        trees: [],
      };
    }
    if (path === "/farmers") return [];
    if (path.startsWith("/species")) {
      return [
        { id: "sp-1", common_name: "Avocado", scientific_name: "Persea americana", varieties: [{ id: "v-1", name: "Hass" }] },
      ];
    }
    if (path.startsWith("/locations")) return { places: ["Eastern"] };
    return [];
  });
});

afterEach(cleanup);

describe("FarmersPage add and upload", () => {
  it("submits new farmer supplier type, species, variety, area, and healthy tree count", async () => {
    const user = userEvent.setup();
    render(<FarmersPage />);

    await user.click(screen.getByRole("button", { name: "+ Add a farmer" }));
    await user.type(screen.getByLabelText("Name"), "Bugesera Co-op");
    await user.selectOptions(screen.getByLabelText(/Type of supplier/i), "cooperative");
    await user.type(screen.getByLabelText(/Species cultivated/i), "Avocado");
    await user.type(screen.getByLabelText("Variety"), "Hass");
    await user.type(screen.getByLabelText(/Area \(Ha\)/i), "3.5");
    await user.type(screen.getByLabelText(/Number of healthy trees/i), "10000");
    await user.click(screen.getByRole("button", { name: "Save farmer" }));

    expect(await screen.findByText(/Bugesera Co-op is saved/i)).toBeInTheDocument();
    const postCall = apiMock.mock.calls.find(([path, opts]) => path === "/farmers" && (opts as { method?: string })?.method === "POST");
    const body = JSON.parse((postCall?.[1] as { body: string }).body);
    expect(body.supplier_type).toBe("cooperative");
    expect(body.species_name).toBe("Avocado");
    expect(body.variety_name).toBe("Hass");
    expect(body.area_hectares).toBe(3.5);
    expect(body.healthy_tree_count).toBe(10000);
  });

  it("previews and imports farmers from an uploaded spreadsheet", async () => {
    const user = userEvent.setup();
    apiUploadMock
      .mockResolvedValueOnce({
        total_rows: 1,
        valid_count: 1,
        invalid_count: 0,
        rows: [
          {
            row_number: 2,
            display_name: "COCFM(HAVUGABAGABO Felicien)",
            phone: "788666215",
            supplier_type: "individual",
            species_name: "Avocado",
            variety_name: "hass",
            area_hectares: null,
            healthy_tree_count: 10000,
            province: null,
            district: "Bugesera",
            sector: "Mayange",
            cell: null,
            village: null,
            valid: true,
            error: null,
          },
        ],
      })
      .mockResolvedValueOnce({
        created_count: 1,
        skipped_count: 0,
        created: [{ id: "f-1", display_name: "COCFM(HAVUGABAGABO Felicien)" }],
        skipped: [],
      });

    render(<FarmersPage />);
    await user.click(screen.getByRole("button", { name: "+ Add a farmer" }));
    await user.click(screen.getByRole("tab", { name: /Upload Excel \/ CSV/i }));

    const file = new File(["csv"], "farmers.csv", { type: "text/csv" });
    await user.upload(screen.getByLabelText(/Choose Excel/i), file);

    expect(await screen.findByText("COCFM(HAVUGABAGABO Felicien)")).toBeInTheDocument();
    expect(screen.getByText("10,000")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Import 1 farmer" }));
    expect(await screen.findByText(/Imported 1 farmer/i)).toBeInTheDocument();
    expect(apiUploadMock).toHaveBeenCalledWith("/farmers/import/preview", expect.any(FormData));
    expect(apiUploadMock).toHaveBeenCalledWith("/farmers/import", expect.any(FormData));
  });
});
