"use client";

import { useEffect, useRef, useState } from "react";
import { CircleMarker, MapContainer, Marker, Polygon, Polyline, Tooltip, useMap, useMapEvents } from "react-leaflet";
import L from "leaflet";
import { ImageryLayer, MapLayerToggle } from "@/components/map-imagery";
import "leaflet/dist/leaflet.css";

export type Corner = [number, number];
type Point = { lat: number; lng: number };
type Place = { label: string; latitude: string; longitude: string };

const centerPinIcon = L.divIcon({
  className: "location-pin",
  iconSize: [18, 18],
  iconAnchor: [9, 9],
});

export function outlineHectares(ring: Corner[]) {
  if (ring.length < 3) return null;
  const radius = 6378137;
  const toRadians = (value: number) => (value * Math.PI) / 180;
  let total = 0;
  for (let index = 0; index < ring.length; index += 1) {
    const [lat1, lon1] = ring[index];
    const [lat2, lon2] = ring[(index + 1) % ring.length];
    total += toRadians(lon2 - lon1) * (2 + Math.sin(toRadians(lat1)) + Math.sin(toRadians(lat2)));
  }
  return Math.abs((total * radius * radius) / 2) / 10000;
}

function Clicks({ onAdd }: { onAdd: (corner: Corner) => void }) {
  useMapEvents({
    click(event) {
      onAdd([Number(event.latlng.lat.toFixed(6)), Number(event.latlng.lng.toFixed(6))]);
    },
  });
  return null;
}

function FitSaved({ ring }: { ring: Corner[] }) {
  const map = useMap();
  const fitted = useRef(false);
  useEffect(() => {
    if (fitted.current || ring.length < 2) return;
    fitted.current = true;
    map.fitBounds(ring, { padding: [24, 24], maxZoom: 16 });
  }, [map, ring]);
  return null;
}

function FocusCenter({ center, focusNonce }: { center: Point | null; focusNonce: number }) {
  const map = useMap();
  useEffect(() => {
    if (!center || focusNonce === 0) return;
    map.setView([center.lat, center.lng], Math.max(map.getZoom(), 17));
  }, [center, focusNonce, map]);
  return null;
}

export function BoundaryDraw({
  ring,
  onChange,
}: {
  ring: Corner[];
  onChange: (ring: Corner[]) => void;
}) {
  const [satellite, setSatellite] = useState(false);
  const [query, setQuery] = useState("");
  const [places, setPlaces] = useState<Place[]>([]);
  const [centerPin, setCenterPin] = useState<Point | null>(null);
  const [focusNonce, setFocusNonce] = useState(0);
  const [searching, setSearching] = useState(false);
  const [locating, setLocating] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const area = outlineHectares(ring);

  function setCenter(lat: number, lng: number) {
    setCenterPin({ lat: Number(lat.toFixed(6)), lng: Number(lng.toFixed(6)) });
    setFocusNonce((value) => value + 1);
  }

  function useCurrentLocation() {
    if (!navigator.geolocation) {
      setNote("This browser cannot read the current location. Search for a place or zoom in on the map instead.");
      return;
    }
    setLocating(true);
    setNote(null);
    navigator.geolocation.getCurrentPosition(
      (position) => {
        setCenter(position.coords.latitude, position.coords.longitude);
        setPlaces([]);
        setLocating(false);
      },
      (error) => {
        setLocating(false);
        setNote(
          error.code === error.PERMISSION_DENIED
            ? "Location permission was denied. Allow location for this site, search for a place, or zoom in on the map."
            : "The current location could not be read. Search for a place or zoom in on the map instead.",
        );
      },
      { enableHighAccuracy: true, timeout: 15000, maximumAge: 0 },
    );
  }

  async function search() {
    const text = query.trim();
    if (text.length < 2) {
      setNote("Type at least two letters to search, or use your current location.");
      setPlaces([]);
      return;
    }
    setSearching(true);
    setNote(null);
    try {
      const response = await fetch(`/api/geocode?q=${encodeURIComponent(text)}`);
      const body = await response.json() as { results?: Place[]; error?: string };
      const results = body.results ?? [];
      setPlaces(results);
      if (body.error) setNote(body.error);
      else if (results.length === 0) setNote("No place matched that name. Zoom in on the map to find your stand.");
      else {
        const first = results[0];
        setCenter(Number(first.latitude), Number(first.longitude));
      }
    } catch {
      setPlaces([]);
      setNote("The place search did not answer. Use current location or zoom in on the map.");
    } finally {
      setSearching(false);
    }
  }

  return (
    <div className="location-picker">
      <div className="location-search">
        <label htmlFor="forest-place-search">Find your forest stand on the map
          <input
            id="forest-place-search"
            value={query}
            placeholder="Village, hill, or landmark in Rwanda"
            autoComplete="off"
            onChange={(event) => setQuery(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") {
                event.preventDefault();
                void search();
              }
            }}
          />
        </label>
        <div className="location-actions">
          <button className="secondary" type="button" onClick={() => void search()} disabled={searching || locating}>
            {searching ? "Searching…" : "Search"}
          </button>
          <button className="secondary" type="button" onClick={useCurrentLocation} disabled={searching || locating}>
            {locating ? "Finding location…" : "Use my current location"}
          </button>
        </div>
      </div>

      {places.length > 1 ? (
        <div className="location-results">
          {places.map((place) => (
            <button
              key={`${place.latitude}-${place.longitude}-${place.label}`}
              className="secondary"
              type="button"
              onClick={() => setCenter(Number(place.latitude), Number(place.longitude))}
            >
              {place.label}
            </button>
          ))}
        </div>
      ) : null}

      <div className="location-map-wrap">
        <MapContainer center={[-1.94, 29.87]} zoom={8} className="location-map" scrollWheelZoom>
          <ImageryLayer satellite={satellite} />
          <FitSaved ring={ring} />
          <FocusCenter center={centerPin} focusNonce={focusNonce} />
          <Clicks onAdd={(corner) => onChange([...ring, corner])} />
          {centerPin ? (
            <Marker
              position={[centerPin.lat, centerPin.lng]}
              icon={centerPinIcon}
              draggable
              eventHandlers={{
                dragend(event) {
                  const next = event.target.getLatLng();
                  setCenterPin({ lat: Number(next.lat.toFixed(6)), lng: Number(next.lng.toFixed(6)) });
                },
              }}
            >
              <Tooltip direction="top" offset={[0, -10]}>
                Stand center ({centerPin.lat.toFixed(5)}, {centerPin.lng.toFixed(5)})
              </Tooltip>
            </Marker>
          ) : null}
          {ring.length >= 2 ? <Polyline positions={ring} pathOptions={{ color: "#1c4636", weight: 2 }} /> : null}
          {ring.length >= 3 ? (
            <Polygon positions={ring} pathOptions={{ color: "#1f8a4c", weight: 2, fillColor: "#1f8a4c", fillOpacity: 0.28 }} />
          ) : null}
          {ring.map((corner, index) => (
            <CircleMarker key={`${corner[0]}-${corner[1]}-${index}`} center={corner} radius={5} pathOptions={{ color: "#ffffff", weight: 2, fillColor: "#1c4636", fillOpacity: 1 }} />
          ))}
        </MapContainer>
        <MapLayerToggle satellite={satellite} onToggle={() => setSatellite((current) => !current)} />
      </div>

      <div className="actions">
        <button className="secondary" type="button" onClick={() => onChange(ring.slice(0, -1))} disabled={ring.length === 0}>Undo corner</button>
        <button className="secondary" type="button" onClick={() => onChange([])} disabled={ring.length === 0}>Clear outline</button>
        {centerPin ? (
          <button className="secondary" type="button" onClick={() => setFocusNonce((value) => value + 1)}>
            Recenter on pin
          </button>
        ) : null}
      </div>

      {note ? <p className="help">{note}</p> : null}
      {centerPin ? (
        <p className="help">
          Stand center pin: {centerPin.lat.toFixed(6)}, {centerPin.lng.toFixed(6)} — click around this pin to place each corner of the forest stand.
        </p>
      ) : null}
      <p className="help">
        Click the map to place each corner. Three corners close the stand.
        {area != null ? ` This outline is about ${area.toLocaleString("en-GB", { maximumFractionDigits: 2 })} hectares.` : ""}
      </p>
    </div>
  );
}
