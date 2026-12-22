import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ComponentProps } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppShell, linksForRole, pathAllowed } from "@/components/AppShell";

vi.mock("next/navigation", () => ({
  usePathname: () => "/dashboard",
  useRouter: () => ({ replace: vi.fn() }),
}));
vi.mock("next/link", () => ({
  default: ({ children, onClick, ...props }: ComponentProps<"a">) => <a {...props} onClick={(event) => { event.preventDefault(); onClick?.(event); }}>{children}</a>,
}));
vi.mock("@/components/farmer-account", () => ({ FarmerAccount: () => <button type="button">Your account</button> }));
vi.mock("@/lib/auth", () => ({
  useAuth: () => ({ user: { id: "officer", full_name: "Field Officer", role: "field_officer" }, logout: vi.fn() }),
}));
vi.mock("@/lib/outbox", () => ({ readOutbox: () => [], removeOutbox: vi.fn() }));

afterEach(cleanup);

describe("workspace navigation", () => {
  it("keeps viewer and administrator route permissions", () => {
    expect(linksForRole("viewer").map(([path]) => path)).toEqual(["/dashboard", "/discover", "/map", "/trees", "/forests"]);
    expect(pathAllowed("viewer", "/monitoring")).toBe(false);
    expect(pathAllowed("viewer", "/discover")).toBe(true);
    expect(pathAllowed("viewer", "/trees/new")).toBe(false);
    expect(pathAllowed("viewer", "/advice")).toBe(true);
    expect(pathAllowed("admin", "/advice")).toBe(true);
    expect(pathAllowed("admin", "/sites")).toBe(false);
    expect(pathAllowed("admin", "/sites/new")).toBe(false);
    expect(pathAllowed("admin", "/batches")).toBe(false);
    expect(pathAllowed("admin", "/batches/batch-1")).toBe(true);
    expect(pathAllowed("admin", "/farmers")).toBe(true);
    expect(pathAllowed("admin", "/nursery")).toBe(true);
    expect(pathAllowed("field_officer", "/sites/new")).toBe(false);
    expect(pathAllowed("field_officer", "/sites")).toBe(false);
    expect(pathAllowed("field_officer", "/batches")).toBe(false);
    expect(pathAllowed("field_officer", "/batches/new")).toBe(false);
    expect(pathAllowed("field_officer", "/batches/batch-1")).toBe(true);
    expect(pathAllowed("field_officer", "/forests")).toBe(false);
    expect(pathAllowed("field_officer", "/forests/new")).toBe(false);
    expect(pathAllowed("field_officer", "/forests/forest-1")).toBe(true);
    expect(pathAllowed("farmer", "/sites")).toBe(false);
    expect(pathAllowed("farmer", "/batches")).toBe(false);
    expect(pathAllowed("farmer", "/forests")).toBe(false);
    expect(pathAllowed("farmer", "/batches/batch-1")).toBe(true);
    expect(pathAllowed("farmer", "/forests/forest-1")).toBe(true);
    expect(pathAllowed("farmer", "/forests/forest-1/edit")).toBe(true);
    expect(linksForRole("admin").map(([path]) => path)).toContain("/agents");
    expect(linksForRole("admin").map(([path]) => path)).toContain("/fmes-preparation");
    expect(linksForRole("field_officer").map(([path]) => path)).not.toContain("/fmes-preparation");
    expect(pathAllowed("admin", "/fmes-preparation")).toBe(true);
    expect(pathAllowed("field_officer", "/fmes-preparation")).toBe(false);
    expect(pathAllowed("viewer", "/fmes-preparation")).toBe(false);
    expect(pathAllowed("admin", "/agents")).toBe(true);
    expect(pathAllowed("field_officer", "/agents")).toBe(false);
    const officerPaths = linksForRole("field_officer").map(([path]) => path);
    expect(officerPaths).not.toContain("/sites");
    expect(officerPaths).not.toContain("/batches");
    expect(officerPaths).not.toContain("/forests");
    expect(officerPaths).toContain("/maintenance");
    expect(officerPaths.indexOf("/farmers")).toBeLessThan(officerPaths.indexOf("/trees"));
    expect(officerPaths.indexOf("/trees")).toBeLessThan(officerPaths.indexOf("/maintenance"));
    expect(officerPaths.indexOf("/maintenance")).toBeLessThan(officerPaths.indexOf("/species"));
    const farmerPaths = linksForRole("farmer").map(([path]) => path);
    expect(farmerPaths).not.toContain("/sites");
    expect(farmerPaths).not.toContain("/batches");
    expect(farmerPaths).not.toContain("/forests");
    expect(farmerPaths).toContain("/trees");
    expect(farmerPaths).toContain("/maintenance");
    expect(pathAllowed("admin", "/maintenance")).toBe(false);
    expect(pathAllowed("viewer", "/maintenance")).toBe(false);
    expect(pathAllowed("farmer", "/maintenance")).toBe(true);
    expect(pathAllowed("field_officer", "/maintenance")).toBe(true);
    expect(pathAllowed("viewer", "/agents")).toBe(false);
    expect(pathAllowed("field_officer", "/carbon")).toBe(true);
    expect(pathAllowed("field_officer", "/carbon", "approved")).toBe(true);
    expect(pathAllowed("farmer", "/carbon", "approved")).toBe(false);
    expect(pathAllowed("viewer", "/carbon")).toBe(false);
    expect(pathAllowed("admin", "/carbon")).toBe(true);
    expect(pathAllowed("admin", "/harvest")).toBe(true);
    const adminPaths = linksForRole("admin").map(([path]) => path);
    expect(adminPaths).not.toContain("/sites");
    expect(adminPaths).not.toContain("/batches");
    expect(adminPaths).toContain("/farmers");
    expect(adminPaths).toContain("/nursery");
    expect(adminPaths.indexOf("/agents")).toBeLessThan(adminPaths.indexOf("/farmers"));
    expect(adminPaths.indexOf("/farmers")).toBeLessThan(adminPaths.indexOf("/trees"));
    expect(adminPaths.indexOf("/forests")).toBeLessThan(adminPaths.indexOf("/harvest"));
    expect(adminPaths.indexOf("/harvest")).toBeLessThan(adminPaths.indexOf("/species"));
    const officerLinks = linksForRole("field_officer").map(([path]) => path);
    expect(officerLinks).toContain("/carbon");
    expect(officerLinks.indexOf("/harvest")).toBeLessThan(officerLinks.indexOf("/carbon"));
    expect(linksForRole("farmer").map(([path]) => path)).not.toContain("/carbon");
    expect(linksForRole("admin").map(([path]) => path)).toContain("/carbon");
  });

  it("groups links and provides an accessible main landmark", () => {
    render(<AppShell><h1>Planting overview</h1></AppShell>);
    expect(screen.getByRole("button", { name: /Advisory AI/ })).toBeInTheDocument();
    expect(screen.getByRole("main")).toHaveAttribute("id", "main");
    expect(screen.getByText("Planting & people")).toBeInTheDocument();
    const plantingGroup = screen.getByText("Planting & people").closest(".shell-nav-group") as HTMLElement;
    expect(within(plantingGroup).getAllByRole("link").map((link) => link.textContent)).toEqual([
      "Farmers",
      "Trees",
      "Maintenance",
      "Species",
    ]);
    expect(screen.getByText("Care & production")).toBeInTheDocument();
  });

  it("opens the navigation drawer, traps focus, and restores focus on Escape", async () => {
    const user = userEvent.setup();
    render(<AppShell><h1>Planting overview</h1></AppShell>);
    const toggle = screen.getByRole("button", { name: /menu/i });
    await user.click(toggle);
    const drawer = screen.getByRole("dialog", { name: "Navigation" });
    const close = within(drawer).getByRole("button", { name: "Close navigation" });
    expect(close).toHaveFocus();
    await user.tab({ shift: true });
    expect(within(drawer).getByRole("button", { name: "Log out" })).toHaveFocus();
    await user.tab();
    expect(close).toHaveFocus();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog", { name: "Navigation" })).not.toBeInTheDocument();
    expect(toggle).toHaveFocus();
    expect(toggle).toHaveAttribute("aria-expanded", "false");
  });

  it("closes the drawer after choosing a destination", async () => {
    const user = userEvent.setup();
    render(<AppShell><h1>Planting overview</h1></AppShell>);
    await user.click(screen.getByRole("button", { name: /menu/i }));
    const drawer = screen.getByRole("dialog", { name: "Navigation" });
    await user.click(within(drawer).getByRole("link", { name: "Trees" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });
});
