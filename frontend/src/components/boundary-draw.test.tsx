import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { BoundaryDraw } from "@/components/boundary-draw";

const setViewMock = vi.fn();

vi.mock("react-leaflet", () => ({
  MapContainer: ({ children, className }: { children: ReactNode; className?: string }) => (
    <div className={className} data-testid="leaflet-map">{children}</div>
  ),
  Marker: ({ children }: { children?: ReactNode }) => <div data-testid="center-pin">{children}</div>,
  Tooltip: ({ children }: { children?: ReactNode }) => <span>{children}</span>,
  Polygon: () => null,
  Polyline: () => null,
  CircleMarker: () => null,
  useMap: () => ({
    getCenter: () => ({ lat: -1.94, lng: 29.87 }),
    getZoom: () => 8,
    setView: setViewMock,
    fitBounds: vi.fn(),
  }),
  useMapEvents: () => null,
}));

vi.mock("leaflet", () => ({
  default: {
    divIcon: () => ({}),
    tileLayer: () => ({ addTo: vi.fn() }),
  },
}));

vi.mock("@/components/map-imagery", () => ({
  ImageryLayer: () => null,
  MapLayerToggle: ({ satellite, onToggle }: { satellite: boolean; onToggle: () => void }) => (
    <button type="button" className="map-layers" onClick={onToggle}>
      {satellite ? "Street map" : "Reference imagery"}
    </button>
  ),
}));

afterEach(() => {
  cleanup();
  setViewMock.mockReset();
});

describe("BoundaryDraw", () => {
  it("keeps the basemap toggle inside the map wrapper and action buttons outside", () => {
    const { container } = render(<BoundaryDraw ring={[]} onChange={vi.fn()} />);
    const mapWrap = container.querySelector(".location-map-wrap") as HTMLElement;
    expect(mapWrap).not.toBeNull();
    expect(mapWrap.querySelector(".map-layers")).not.toBeNull();
    expect(mapWrap.querySelector(".actions")).toBeNull();
    expect(screen.getByRole("button", { name: "Undo corner" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Clear outline" })).toBeInTheDocument();
  });

  it("locates the user with GPS, places the stand center pin, and zooms to their position", async () => {
    const user = userEvent.setup();
    const getCurrentPosition = vi.fn((success: PositionCallback) => {
      success({
        coords: { latitude: -1.965432, longitude: 30.112233 },
      } as GeolocationPosition);
    });
    Object.defineProperty(navigator, "geolocation", {
      value: { getCurrentPosition },
      configurable: true,
    });

    render(<BoundaryDraw ring={[]} onChange={vi.fn()} />);
    await user.click(screen.getByRole("button", { name: "Use my current location" }));

    expect(getCurrentPosition).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId("center-pin")).toBeInTheDocument();
    expect(screen.getByText(/Stand center pin: -1\.965432, 30\.112233/)).toBeInTheDocument();
    expect(setViewMock).toHaveBeenCalledWith([-1.965432, 30.112233], 17);
  });
});
