import React, { useCallback, useState } from "react";
import { ScrollView, View } from "react-native";
import { useFocusEffect, useLocalSearchParams, useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { FeatureGuard } from "@/src/features";
import { api, fmtDate } from "@/src/api";
import { FloorPlan, findSpot } from "@/src/components/FloorPlan";
import { Choice } from "@/src/home/forms";
import { HomeStage } from "@/src/home/IsoHome";
import { TEMPLATES } from "@/src/home/templates";
import { ASSET_ICON } from "@/src/home/visual";
import { Icon } from "@/src/ui";
import { ASSET_TYPES, Asset, GRID, ROOM_TYPES, Room, labelOf } from "@/src/home/types";
import { space, useTheme } from "@/src/theme";
import { Badge, Button, Card, Chip, ErrorView, Footer, Header, Input, Loading, T, toast } from "@/src/ui";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

// The setup journey. Every step saves to the server as you go, so closing the app loses nothing; "Continue later" just leaves.
function HomeSetupScreen() {
  const { colors } = useTheme();
  const router = useRouter();
  const insets = useSafeAreaInsets();
  const { step: stepParam } = useLocalSearchParams<{ step?: string }>();
  const [d, setD] = useState<any>(null);
  const [error, setError] = useState("");
  const [step, setStep] = useState<string>(stepParam || "");
  const [busy, setBusy] = useState("");

  const load = useCallback(async () => {
    try {
      const x = await api("/home/overview");
      setD(x);
      setStep((s) => s || x.step_order.find((k: string) => x.steps[k] !== "done") || "basic");
    } catch (e: any) { setError(e.message === "No household yet" ? "You need a membership to set up your home." : e.message); }
  }, []);
  useFocusEffect(useCallback(() => { load(); }, [load]));

  if (error) return <View style={{ flex: 1, backgroundColor: colors.surface }}><Header title="Set up your home" /><ErrorView message={error} onRetry={load} /></View>;
  if (!d) return <Loading />;
  const hid = d.household.id;
  const call = async (key: string, path: string, method: string, body?: any, ok?: string) => {
    setBusy(key);
    try { const r = await api(`/home/${hid}${path}`, { method, body }); if (ok) toast(ok); await load(); return r; }
    catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); }
  };
  const order: string[] = d.step_order;
  const idx = order.indexOf(step);
  const go = (s: string) => setStep(s);
  const props = { d, hid, call, busy, go, router };

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title="Set up your home" subtitle={`${d.score}% complete · saved as you go`} />
      <View style={{ height: 52, justifyContent: "center" }}>
        <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space.sm, paddingHorizontal: space.lg }} testID="setup-tracker">
          {order.map((k, i) => (
            <Chip key={k} testID={`setup-step-${k}`} selected={k === step} onPress={() => go(k)}
              label={`${d.steps[k] === "done" ? "✓ " : d.steps[k] === "started" ? "• " : ""}${i + 1}. ${d.step_labels[k]}`} />
          ))}
        </ScrollView>
      </View>
      <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: space.lg, gap: space.lg, paddingBottom: space.xxl }}>
        {step === "basic" ? <Basic {...props} /> : null}
        {step === "layout" ? <Layout {...props} /> : null}
        {step === "bathrooms" ? <Bathrooms {...props} /> : null}
        {step === "kitchen" ? <Kitchen {...props} /> : null}
        {step === "rooms" ? <Rooms {...props} /> : null}
        {step === "assets" ? <Assets {...props} /> : null}
        {step === "preferences" ? <Prefs {...props} /> : null}
        {step === "care_plan" ? <CarePlan {...props} /> : null}
        {step === "home_3d" ? <HomeView {...props} /> : null}
        {step === "ready" ? <Ready {...props} /> : null}
      </ScrollView>
      <Footer bottom={insets.bottom}>
        <View style={{ flexDirection: "row", gap: space.sm }}>
          <Button variant="secondary" title="Continue later" style={{ flex: 1 }} testID="setup-later" onPress={() => router.replace("/my-home")} />
          {idx < order.length - 1 ? <Button title="Next" style={{ flex: 1 }} testID="setup-next" onPress={() => go(order[idx + 1])} /> : <Button title="Done" style={{ flex: 1 }} testID="setup-done" onPress={() => router.replace("/my-home")} />}
        </View>
      </Footer>
    </View>
  );
}

type P = { d: any; hid: string; call: (k: string, p: string, m: string, b?: any, ok?: string) => Promise<any>; busy: string; go: (s: string) => void; router: any };

function Note({ children }: { children: React.ReactNode }) {
  const { colors } = useTheme();
  return <T v="small" color={colors.muted}>{children}</T>;
}

function Basic({ d, call, busy }: P) {
  const h = d.household, det = d.profile.details || {};
  const needsAddress = !(h.flat && h.society && h.locality && h.pincode);
  const [a, setA] = useState({ name: h.name || "", flat: h.flat || "", society: h.society || "", address: h.address || "", locality: h.locality || "", city: h.city || "Gurugram", pincode: h.pincode || "" });
  const [x, setX] = useState({ home_type: det.home_type || "", size_sqft: det.size_sqft ? String(det.size_sqft) : "", occupants: det.occupants ? String(det.occupants) : "", preferred_contact: det.preferred_contact || "", access_instructions: det.access_instructions || h.access_instructions || "" });
  const save = async () => {
    if (needsAddress) { const r = await call("addr", "/address", "PUT", a); if (!r) return; }
    const body: any = {};
    if (x.home_type) body.home_type = x.home_type;
    if (x.size_sqft) body.size_sqft = Number(x.size_sqft);
    if (x.occupants) body.occupants = Number(x.occupants);
    if (x.preferred_contact) body.preferred_contact = x.preferred_contact;
    if (x.access_instructions) body.access_instructions = x.access_instructions;
    await call("details", "/details", "PUT", body, "Saved");
  };
  return (
    <Card style={{ gap: space.md }}>
      <T v="h3">About your home</T>
      {needsAddress ? (
        <>
          <Input label="Household name" value={a.name} onChangeText={(v) => setA({ ...a, name: v })} placeholder="e.g. Sharma Residence" testID="basic-name" />
          <Input label="Flat / house number" value={a.flat} onChangeText={(v) => setA({ ...a, flat: v })} testID="basic-flat" />
          <Input label="Apartment / society" value={a.society} onChangeText={(v) => setA({ ...a, society: v })} testID="basic-society" />
          <Input label="Locality" value={a.locality} onChangeText={(v) => setA({ ...a, locality: v })} testID="basic-locality" />
          <Input label="PIN code" value={a.pincode} onChangeText={(v) => setA({ ...a, pincode: v })} keyboardType="number-pad" testID="basic-pincode" />
        </>
      ) : (
        <Note>{h.flat}, {h.society}, {h.locality} {h.pincode}. To change your address, use Profile → Households; changes go to TezHelp for approval.</Note>
      )}
      <Choice label="Household type" options={["apartment", "independent_house", "villa", "other"]} value={x.home_type} onChange={(v) => setX({ ...x, home_type: v })} testID="basic-type" />
      <Input label="Approximate size (sq ft)" value={x.size_sqft} onChangeText={(v) => setX({ ...x, size_sqft: v.replace(/\D/g, "") })} keyboardType="number-pad" testID="basic-size" />
      <Input label="People living here (optional)" value={x.occupants} onChangeText={(v) => setX({ ...x, occupants: v.replace(/\D/g, "") })} keyboardType="number-pad" />
      <Choice label="Preferred contact" options={["whatsapp", "call", "in_app"]} value={x.preferred_contact} onChange={(v) => setX({ ...x, preferred_contact: v })} testID="basic-contact" />
      <Input label="Access instructions" value={x.access_instructions} onChangeText={(v) => setX({ ...x, access_instructions: v })} multiline placeholder="Guard, lift, parking, pets…" />
      <Button title="Save" loading={busy === "details" || busy === "addr"} onPress={save} testID="basic-save" />
    </Card>
  );
}

function Layout({ d, hid, call, busy }: P) {
  const { colors } = useTheme();
  const rooms: Room[] = d.rooms;
  const [floor, setFloor] = useState(0);
  const [sel, setSel] = useState<string | null>(null);
  const [type, setType] = useState("bedroom");
  const [name, setName] = useState("");
  const [w, setW] = useState(340);
  const selected = rooms.find((r) => r.id === sel) || null;
  const floors = Math.max(1, ...rooms.map((r) => (r.floor || 0) + 1));
  const add = async () => {
    const spot = findSpot(rooms, floor, 3, 3) || findSpot(rooms, floor, 2, 2);
    if (!spot) return toast("This floor is full. Try another floor.", "error");
    const r = await call("add", "/rooms", "POST", { type, name: name.trim() || labelOf(ROOM_TYPES, type), floor, pos: spot });
    if (r?.id) { setSel(r.id); setName(""); }
  };
  const move = (dx: number, dy: number, dw = 0, dh = 0) => {
    if (!selected?.pos) return;
    const p = selected.pos;
    const next = { x: Math.max(0, p.x + dx), y: Math.max(0, p.y + dy), w: Math.max(1, p.w + dw), h: Math.max(1, p.h + dh) };
    if (next.x + next.w > GRID || next.y + next.h > GRID) return;
    call("move", `/rooms/${selected.id}`, "PUT", { pos: next });
  };
  const applyTemplate = async (key: string) => {
    const t = TEMPLATES.find((x) => x.key === key);
    if (!t) return;
    for (const room of t.rooms.slice(0, -1)) await api(`/home/${hid}/rooms`, { method: "POST", body: room });
    const last = t.rooms[t.rooms.length - 1];
    await call("tpl", "/rooms", "POST", last, `${t.label} layout added. Now adjust it to match your home.`);
  };
  return (
    <View style={{ gap: space.lg }} onLayout={(e) => setW(Math.min(e.nativeEvent.layout.width, 520))}>
      {!rooms.length ? (
        <Card style={{ gap: space.md }} testID="layout-templates">
          <T v="h3">Start with a ready layout</T>
          <Note>Pick what is closest to your home. You can move, resize and rename every room afterwards.</Note>
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
            {TEMPLATES.map((t) => (
              <Card key={t.key} onPress={() => applyTemplate(t.key)} testID={`tpl-${t.key}`} style={{ flexGrow: 1, flexBasis: "45%", gap: 2 }}>
                <T v="h3">{t.label}</T><T v="caption" color={colors.muted}>{t.blurb}</T>
              </Card>
            ))}
          </View>
        </Card>
      ) : null}
      <Card style={{ gap: space.md }}>
        <T v="h3">{rooms.length ? "Add a room" : "Or add rooms one by one"}</T>
        <Note>Add rooms, then use the arrows to place and resize them. It doesn&apos;t need to be exact.</Note>
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
          {ROOM_TYPES.map(([k, l]) => <Chip key={k} label={l} selected={type === k} onPress={() => setType(k)} testID={`room-type-${k}`} />)}
        </View>
        <Input label="Room name (optional)" value={name} onChangeText={setName} placeholder={labelOf(ROOM_TYPES, type)} />
        <Button title={`Add ${labelOf(ROOM_TYPES, type).toLowerCase()}`} icon="plus" loading={busy === "add"} onPress={add} testID="room-add" />
      </Card>
      {floors > 1 || rooms.length ? (
        <View style={{ flexDirection: "row", gap: space.sm }}>
          {Array.from({ length: Math.min(floors + 1, 4) }).map((_, i) => <Chip key={i} label={i === 0 ? "Ground" : `Floor ${i}`} selected={floor === i} onPress={() => { setFloor(i); setSel(null); }} testID={`floor-tab-${i}`} />)}
        </View>
      ) : null}
      <View style={{ alignItems: "center" }}><FloorPlan rooms={rooms} assets={d.assets} floor={floor} selectedId={sel} onSelect={(r) => setSel(r.id)} size={w} /></View>
      {rooms.some((r) => r.pos) ? (
        <View style={{ gap: space.xs }} testID="layout-3d">
          <T v="label" color={colors.muted}>Your home in 3D (updates as you edit)</T>
          <HomeStage rooms={rooms} assets={d.assets} selectedId={sel} onSelect={(r) => setSel(r.id)} width={w} modes={false} />
        </View>
      ) : null}
      {rooms.some((r) => !r.pos) ? (
        <View style={{ gap: space.xs }} testID="unplaced-rooms">
          <T v="label" color={colors.muted}>Not on the plan yet (tap one, then place it)</T>
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
            {rooms.filter((r) => !r.pos).map((r) => <Chip key={r.id} label={r.name} selected={sel === r.id} onPress={() => setSel(r.id)} testID={`unplaced-${r.id}`} />)}
          </View>
        </View>
      ) : null}
      {selected && !selected.pos ? (
        <Card style={{ gap: space.sm }} testID="room-editor">
          <T v="h3">{selected.name}</T>
          <Button small title="Place on floor plan" testID="room-place" onPress={() => { const spot = findSpot(rooms, floor, 3, 2) || findSpot(rooms, floor, 2, 2); if (!spot) return toast("This floor is full. Try another floor.", "error"); call("place", `/rooms/${selected.id}`, "PUT", { pos: spot, floor }); }} />
        </Card>
      ) : null}
      {selected?.pos ? (
        <Card style={{ gap: space.sm }} testID="room-editor">
          <T v="h3">{selected.name}</T>
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
            <Button small variant="secondary" title="←" onPress={() => move(-1, 0)} testID="room-left" />
            <Button small variant="secondary" title="→" onPress={() => move(1, 0)} testID="room-right" />
            <Button small variant="secondary" title="↑" onPress={() => move(0, -1)} testID="room-up" />
            <Button small variant="secondary" title="↓" onPress={() => move(0, 1)} testID="room-down" />
            <Button small variant="secondary" title="Wider" onPress={() => move(0, 0, 1, 0)} testID="room-wider" />
            <Button small variant="secondary" title="Narrower" onPress={() => move(0, 0, -1, 0)} />
            <Button small variant="secondary" title="Taller" onPress={() => move(0, 0, 0, 1)} />
            <Button small variant="secondary" title="Shorter" onPress={() => move(0, 0, 0, -1)} />
          </View>
          <Button small variant="danger" title="Remove room" onPress={async () => { await call("del", `/rooms/${selected.id}`, "DELETE"); setSel(null); }} testID="room-delete" />
        </Card>
      ) : <T v="small" color={colors.muted}>Tap a room to move or resize it.</T>}
    </View>
  );
}

function Bathrooms({ d, hid, call, busy }: P) {
  const baths: any[] = d.bathrooms;
  if (!baths.length) return <Card><T>No bathrooms yet. Add them in the layout step.</T></Card>;
  return <View style={{ gap: space.lg }}>{baths.map((b) => <EntityForm key={b.id} title={b.label || "Bathroom"} path={`/bathrooms/${b.id}`} item={b} busy={busy} call={call} testID={`bath-${b.id}`}
    fields={[["bathroom_type", "Type", ["attached", "common", "powder", "outdoor"]], ["shower_area", "Shower / bathing area", ["shower_cubicle", "bathtub", "open_shower", "none"]], ["wc_type", "WC type", ["western", "indian", "both"]],
      ["washbasin", "Washbasin", ["yes", "no"]], ["shower_glass", "Shower glass", ["yes", "no"]], ["tiles", "Tiles", ["ceramic", "vitrified", "stone", "other"]], ["exhaust_fan", "Exhaust fan", ["yes", "no"]],
      ["water_stains", "Hard-water stains", ["none", "light", "heavy"]], ["condition", "Current condition", ["good", "fair", "poor"]]]}
    texts={[["size_sqft", "Approximate size (sq ft)"], ["cleaning_preferences", "Cleaning preferences"], ["special_instructions", "Special instructions"]]} />)}</View>;
}

function Kitchen({ d, call, busy }: P) {
  const k = d.kitchens[0];
  if (!k) return (
    <Card style={{ gap: space.md }}>
      <T v="h3">Your kitchen</T>
      <Note>Add your kitchen to the layout so we can profile it. Kitchen cleaning is a separate service unless your plan says otherwise.</Note>
      <Button title="Add kitchen" icon="plus" loading={busy === "kadd"} testID="kitchen-add" onPress={() => call("kadd", "/rooms", "POST", { type: "kitchen", name: "Kitchen", pos: findSpot(d.rooms, 0, 3, 2) || undefined })} />
    </Card>
  );
  return <EntityForm title="Kitchen" path={`/kitchens/${k.id}`} item={k} busy={busy} call={call} testID="kitchen"
    fields={[["kitchen_type", "Type", ["modular", "open", "semi_open", "basic"]], ["countertop", "Countertop", ["granite", "marble", "quartz", "steel", "other"]], ["sink", "Sink", ["single", "double", "none"]],
      ["stove", "Stove", ["gas_hob", "induction", "both"]], ["chimney", "Chimney", ["yes", "no"]], ["exhaust", "Exhaust", ["yes", "no"]], ["cabinets", "Cabinets", ["modular", "wooden", "none"]],
      ["refrigerator", "Refrigerator", ["yes", "no"]], ["condition", "Current condition", ["good", "fair", "poor"]]]}
    texts={[["size_sqft", "Approximate size (sq ft)"], ["other_assets", "Other assets"], ["cleaning_preferences", "Cleaning preferences"], ["notes", "Notes"]]} />;
}

function EntityForm({ title, path, item, fields, texts, busy, call, testID }: { title: string; path: string; item: any; fields: [string, string, string[]][]; texts: [string, string][]; busy: string; call: P["call"]; testID: string }) {
  const [v, setV] = useState<Record<string, any>>(() => Object.fromEntries([...fields, ...texts.map(([k]) => [k])].map((f) => [f[0], item[f[0]] ?? ""])));
  return (
    <Card style={{ gap: space.md }} testID={testID}>
      <T v="h3">{title}</T>
      {fields.map(([k, l, o]) => <Choice key={k} label={l} options={o} value={v[k]} onChange={(x) => setV({ ...v, [k]: x })} testID={`${testID}-${k}`} />)}
      {texts.map(([k, l]) => <Input key={k} label={l} value={String(v[k] ?? "")} onChangeText={(x) => setV({ ...v, [k]: x })} multiline={k !== "size_sqft"} />)}
      <Note>Photos can be added by your home specialist during a Gold inspection. In-app photo upload is coming.</Note>
      <Button title="Save" loading={busy === testID} testID={`${testID}-save`}
        onPress={() => call(testID, path, "PUT", Object.fromEntries(Object.entries(v).filter(([, x]) => x !== "" && x !== null).map(([k, x]) => [k, k === "size_sqft" ? Number(x) : x])), "Saved")} />
    </Card>
  );
}

function Rooms({ d, call, busy }: P) {
  const rooms: Room[] = d.rooms.filter((r: Room) => r.type !== "bathroom" && r.type !== "kitchen");
  const [edit, setEdit] = useState<Record<string, { notes?: string; size_sqft?: string; name?: string }>>({});
  if (!rooms.length) return <Card><T>No rooms yet. Add bedrooms, living areas and more in the layout step.</T></Card>;
  return (
    <View style={{ gap: space.lg }}>
      {rooms.map((r) => {
        const e = edit[r.id] || {};
        return (
          <Card key={r.id} style={{ gap: space.md }} testID={`room-card-${r.id}`}>
            <T v="h3">{r.name} <T v="small">· {labelOf(ROOM_TYPES, r.type)}</T></T>
            <Input label="Name" value={e.name ?? r.name} onChangeText={(v) => setEdit({ ...edit, [r.id]: { ...e, name: v } })} />
            <Input label="Approximate size (sq ft)" value={e.size_sqft ?? (r.size_sqft ? String(r.size_sqft) : "")} keyboardType="number-pad" onChangeText={(v) => setEdit({ ...edit, [r.id]: { ...e, size_sqft: v.replace(/\D/g, "") } })} />
            <Input label="Notes & service preferences" value={e.notes ?? r.notes ?? ""} multiline onChangeText={(v) => setEdit({ ...edit, [r.id]: { ...e, notes: v } })} />
            <Button small title="Save room" loading={busy === `r${r.id}`} onPress={() => call(`r${r.id}`, `/rooms/${r.id}`, "PUT", { name: e.name ?? r.name, notes: e.notes ?? r.notes ?? "", ...(e.size_sqft ? { size_sqft: Number(e.size_sqft) } : {}) }, "Saved")} />
          </Card>
        );
      })}
    </View>
  );
}

function Assets({ d, call, busy }: P) {
  const { colors } = useTheme();
  const [cat, setCat] = useState("air_conditioner");
  const [roomId, setRoomId] = useState<string>("");
  const roomName = (id?: string | null) => d.rooms.find((r: Room) => r.id === id)?.name;
  const [f, setF] = useState({ brand: "", model: "", last_service_on: "", installed_on: "", warranty_until: "" });
  const assets: Asset[] = d.assets;
  const add = async () => {
    const body: any = { category: cat, brand: f.brand, model: f.model };
    if (roomId) body.room_id = roomId;
    for (const k of ["last_service_on", "installed_on", "warranty_until"] as const) if (f[k]) body[k] = f[k];
    const r = await call("asset", "/assets", "POST", body, "Added");
    if (r) setF({ brand: "", model: "", last_service_on: "", installed_on: "", warranty_until: "" });
  };
  return (
    <View style={{ gap: space.lg }}>
      <Card style={{ gap: space.md }}>
        <T v="h3">Appliances & assets</T>
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>{ASSET_TYPES.map(([k, l]) => <Chip key={k} label={l} selected={cat === k} onPress={() => setCat(k)} testID={`asset-cat-${k}`} />)}</View>
        {d.rooms.length ? (
          <View style={{ gap: space.xs }}>
            <T v="label" color={colors.muted}>Which room is it in?</T>
            <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
              {d.rooms.map((r: Room) => <Chip key={r.id} label={r.name} selected={roomId === r.id} onPress={() => setRoomId(roomId === r.id ? "" : r.id)} testID={`asset-room-${r.id}`} />)}
            </View>
          </View>
        ) : null}
        <Input label="Brand" value={f.brand} onChangeText={(v) => setF({ ...f, brand: v })} testID="asset-brand" />
        <Input label="Model (optional)" value={f.model} onChangeText={(v) => setF({ ...f, model: v })} />
        <Input label="Last serviced (YYYY-MM-DD)" value={f.last_service_on} onChangeText={(v) => setF({ ...f, last_service_on: v })} placeholder="2026-06-15" testID="asset-last" />
        <Input label="Installed on (optional)" value={f.installed_on} onChangeText={(v) => setF({ ...f, installed_on: v })} placeholder="2024-03-01" />
        <Input label="Warranty until (optional)" value={f.warranty_until} onChangeText={(v) => setF({ ...f, warranty_until: v })} placeholder="2027-03-01" />
        <Button title="Add asset" icon="plus" loading={busy === "asset"} onPress={add} testID="asset-add" />
      </Card>
      {assets.map((a) => (
        <Card key={a.id} style={{ gap: 4 }} testID={`asset-${a.id}`}>
          <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: space.sm }}>
            <Icon name={(ASSET_ICON[a.category] || "box") as any} size={18} color={colors.brandPrimary} />
            <T v="h3" style={{ flex: 1 }}>{labelOf(ASSET_TYPES, a.category)}{a.brand ? ` · ${a.brand}` : ""}{roomName(a.room_id) ? ` · ${roomName(a.room_id)}` : ""}</T>
            {a.maintenance_state === "overdue" ? <Badge label="Overdue" /> : a.maintenance_state === "soon" ? <Badge label="Due soon" /> : null}
          </View>
          <T v="small" color={colors.muted}>{a.next_service_on ? `Next service suggested ${fmtDate(a.next_service_on)} (every ${a.interval_days} days)` : "Add a last-service or install date to get reminders"}</T>
          <Button small variant="ghost" title="Remove" onPress={() => call(`d${a.id}`, `/assets/${a.id}`, "DELETE")} />
        </Card>
      ))}
    </View>
  );
}

function Prefs({ d, hid, call, busy }: P) {
  const det = d.profile.details || {};
  const [hours, setHours] = useState(det.service_hours || "");
  const [days, setDays] = useState<number[]>(d.schedule?.weekdays || []);
  const [prefs, setPrefs] = useState(det.preferences || d.household.preferences || "");
  const save = async () => {
    await call("prefs", "/details", "PUT", { ...(hours ? { service_hours: hours } : {}), ...(prefs ? { preferences: prefs } : {}) });
    if (days.length) await call("sched", "/schedule", "PUT", { weekdays: days, time: /^\d\d:\d\d$/.test(hours.slice(0, 5)) ? hours.slice(0, 5) : "" }, "Saved");
  };
  return (
    <Card style={{ gap: space.md }}>
      <T v="h3">Home preferences</T>
      <Input label="Preferred service hours" value={hours} onChangeText={setHours} placeholder="10:00-14:00" testID="pref-hours" />
      <View style={{ gap: space.xs }}>
        <T v="label">Preferred days</T>
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
          {DAYS.map((l, i) => <Chip key={l} label={l} selected={days.includes(i)} onPress={() => setDays((s) => (s.includes(i) ? s.filter((x) => x !== i) : [...s, i]))} testID={`pref-day-${i}`} />)}
        </View>
      </View>
      <Input label="Anything we should know?" value={prefs} onChangeText={setPrefs} multiline placeholder="Eco-friendly products, mornings only…" />
      <Button title="Save preferences" loading={busy === "prefs" || busy === "sched"} onPress={save} testID="pref-save" />
    </Card>
  );
}

function CarePlan({ d, hid, call, busy, router }: P) {
  const { colors } = useTheme();
  const plan = d.care_plan;
  return (
    <View style={{ gap: space.lg }}>
      <Card style={{ gap: space.md }}>
        <T v="h3">Your home care plan</T>
        <Note>Built from your home profile{d.inspection?.status === "completed" ? " and your inspection" : ""}. Suggestions only: nothing paid is added to your bill or schedule unless you confirm it.</Note>
        <Button title={plan ? "Refresh plan" : "Generate my plan"} loading={busy === "plan"} onPress={() => call("plan", "/care-plan/generate", "POST", undefined, "Plan updated")} testID="plan-generate" />
      </Card>
      {(plan?.items || []).map((it: any, i: number) => (
        <Card key={i} style={{ gap: 4 }} testID={`plan-item-${i}`}>
          <View style={{ flexDirection: "row", justifyContent: "space-between", gap: space.sm }}>
            <T v="h3" style={{ flex: 1 }}>{it.title}</T>
            <Badge label={it.kind === "included" ? "Included" : it.kind === "maintenance" ? "Maintenance" : "Suggested"} />
          </View>
          {it.detail ? <T v="small" color={colors.muted}>{it.detail}</T> : null}
          {it.requires_consent ? <Button small variant="secondary" title="I'm interested" testID={`plan-confirm-${i}`} onPress={async () => { const t = await call(`c${i}`, `/care-plan/items/${i}/confirm`, "POST", undefined, "Noted. Nothing has been booked or charged."); if (t?.book_link) router.push(t.book_link); }} /> : null}
        </Card>
      ))}
    </View>
  );
}

function HomeView({ d, router }: P) {
  const [w, setW] = useState(340);
  const [sel, setSel] = useState<string | null>(null);
  return (
    <Card style={{ gap: space.md }}>
      <View onLayout={(e) => setW(Math.min(e.nativeEvent.layout.width, 520))} style={{ height: 0 }} />
      <T v="h3">My Home view</T>
      <T v="small">Your layout as a 3D home. Rotate it, switch floors, and tap a room.</T>
      {d.rooms.some((r: Room) => r.pos) ? <HomeStage rooms={d.rooms} assets={d.assets} selectedId={sel} onSelect={(r) => setSel(r.id)} width={w} /> : null}
      <Button title="Open My Home" onPress={() => router.replace("/my-home")} testID="open-my-home" />
    </Card>
  );
}

function Ready({ d }: P) {
  const { colors } = useTheme();
  const r = d.readiness;
  return (
    <Card style={{ gap: space.sm }} testID="readiness">
      <T v="h3">{r.ready ? "Your home is ready for service" : "Almost there"}</T>
      {r.items.map((i: any) => <T key={i.key} color={i.ok ? colors.success : colors.muted}>{i.ok ? "✓" : "○"} {i.label}</T>)}
      {d.tier === "gold" && !r.items.find((i: any) => i.key === "inspection_done")?.ok ? <T v="small" color={colors.muted}>Your membership stays fully usable while the inspection is pending.</T> : null}
    </Card>
  );
}


export default function HomeSetup() {
  return <FeatureGuard feature="home_profile"><HomeSetupScreen /></FeatureGuard>;
}
