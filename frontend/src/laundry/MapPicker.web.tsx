import React, { useEffect, useRef, useState } from "react";
import { View } from "react-native";
import L from "leaflet";
import "leaflet/dist/leaflet.css";

import { currentFix } from "@/src/utils/location";
import { radius, space, useTheme } from "@/src/theme";
import { Button, Icon, Input, T } from "@/src/ui";

export type Point = { lat: number; lng: number };
const INDIA: [number, number] = [22.9, 79.6];

async function geocode(q: { postalcode?: string; text?: string }): Promise<[number, number, number] | null> {
  try {
    const u = new URL("https://nominatim.openstreetmap.org/search");
    u.searchParams.set("format", "json"); u.searchParams.set("countrycodes", "in"); u.searchParams.set("limit", "1");
    if (q.postalcode) u.searchParams.set("postalcode", q.postalcode); else u.searchParams.set("q", q.text || "");
    const r = await (await fetch(u.toString(), { headers: { Accept: "application/json" } })).json();
    return r?.[0] ? [Number(r[0].lat), Number(r[0].lon), q.postalcode ? 15 : 17] : null;
  } catch { return null; }
}

/** Move the map so the pin sits on your door, then confirm. Needs the person's own internet for the map tiles. */
export default function MapPicker({ pincode, value, onChange }: { pincode: string; value: Point | null; onChange: (p: Point) => void }) {
  const { colors } = useTheme();
  const box = useRef<any>(null);
  const map = useRef<L.Map | null>(null);
  const [center, setCenter] = useState<Point | null>(value);
  const [zoom, setZoom] = useState(5);
  const [q, setQ] = useState("");
  const [note, setNote] = useState("");
  const pinned = !!value && !!center && Math.abs(value.lat - center.lat) < 1e-6 && Math.abs(value.lng - center.lng) < 1e-6;

  useEffect(() => {
    if (!box.current || map.current) return;
    const m = L.map(box.current, { zoomControl: true, attributionControl: true }).setView(value ? [value.lat, value.lng] : INDIA, value ? 18 : 5);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: "© OpenStreetMap" }).addTo(m);
    const sync = () => { const c = m.getCenter(); setCenter({ lat: +c.lat.toFixed(6), lng: +c.lng.toFixed(6) }); setZoom(m.getZoom()); };
    m.on("moveend", sync); sync();
    map.current = m;
    setTimeout(() => m.invalidateSize(), 200);
    return () => { m.remove(); map.current = null; };
  }, []); // eslint-disable-line

  useEffect(() => {
    if (value || !map.current || !/^\d{6}$/.test(pincode)) return;
    let off = false;
    geocode({ postalcode: pincode }).then((g) => { if (!off && g && map.current) map.current.setView([g[0], g[1]], g[2]); else if (!off && !g) setNote("Could not find that pincode on the map. Search for your street, or use your location."); });
    return () => { off = true; };
  }, [pincode]); // eslint-disable-line

  const go = (lat: number, lng: number, zoom = 18) => map.current?.setView([lat, lng], zoom);
  const here = async () => {
    setNote("Finding you…");
    const f = await currentFix();
    if (!f) return setNote("Could not read your location. Allow location in your browser, or search for your street.");
    go(f.lat, f.lng, 18); setNote("");
    onChange({ lat: +f.lat.toFixed(6), lng: +f.lng.toFixed(6) });
  };
  const search = async () => {
    if (q.trim().length < 3) return;
    const g = await geocode({ text: `${q}, ${pincode}` }) || await geocode({ text: q });
    if (g) { go(g[0], g[1], g[2]); setNote(""); } else setNote("Could not find that. Try a nearby landmark.");
  };

  return (
    <View style={{ gap: space.sm }}>
      <View style={{ flexDirection: "row", gap: space.sm, alignItems: "flex-end" }}>
        <View style={{ flex: 1 }}><Input value={q} onChangeText={setQ} placeholder="Search your street or building" onSubmitEditing={search} testID="map-search" /></View>
        <Button small variant="secondary" title="Search" onPress={search} />
      </View>
      <View style={{ height: 300, borderRadius: radius.md, overflow: "hidden", borderWidth: 1.5, borderColor: pinned ? colors.success : colors.border }}>
        <div ref={box} data-testid="map" style={{ width: "100%", height: "100%" }} />
        <View pointerEvents="none" style={{ position: "absolute", left: 0, right: 0, top: 0, bottom: 0, alignItems: "center", justifyContent: "center", zIndex: 1000 }}>
          <View style={{ marginBottom: 34 }}><Icon name="map-pin" size={40} color={colors.brandPrimary} /></View>
        </View>
      </View>
      <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
        <Button small variant="outline" icon="locate-fixed" title="Use my location" onPress={here} testID="map-here" />
        <Button small testID="map-confirm" icon="check" title={pinned ? "Location pinned" : "Confirm this spot"} disabled={!center || pinned || zoom < 15} onPress={() => center && onChange(center)} />
      </View>
      <T v="caption" color={pinned ? colors.success : colors.muted} testID="map-status">{pinned ? `Pinned: ${value!.lat}, ${value!.lng}` : (zoom < 15 ? "Zoom in until you can see your building, then confirm." : "Move the map until the pin is exactly on your door, then confirm.")}</T>
      {note ? <T v="caption" color={colors.error}>{note}</T> : null}
    </View>
  );
}
