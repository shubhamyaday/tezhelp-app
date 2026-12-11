import React from "react";
import { View } from "react-native";

import { useT } from "@/src/i18n";
import MapPicker, { Point } from "@/src/laundry/MapPicker";
import { space } from "@/src/theme";
import { Input, T } from "@/src/ui";

export type Addr = { pincode: string; flat: string; address: string; landmark: string; lat: number | null; lng: number | null };
export const emptyAddr: Addr = { pincode: "", flat: "", address: "", landmark: "", lat: null, lng: null };
export const addrOk = (a: Addr) => /^[1-9]\d{5}$/.test(a.pincode) && !!a.flat.trim() && a.address.trim().length >= 6 && a.lat != null && a.lng != null;

/** The full address and an exact map pin. A Pro uses the pin to find the door, so it is required. */
export function AddressFields({ value, onChange, lockPincode }: { value: Addr; onChange: (a: Addr) => void; lockPincode?: boolean }) {
  const { t } = useT();
  const set = (k: keyof Addr) => (v: string) => onChange({ ...value, [k]: v, ...(k === "pincode" ? { lat: null, lng: null } : {}) });
  const pt: Point | null = value.lat != null && value.lng != null ? { lat: value.lat, lng: value.lng } : null;
  return (
    <View style={{ gap: space.lg }}>
      {!lockPincode ? <Input label={t("Pincode")} value={value.pincode} onChangeText={(v) => set("pincode")(v.replace(/\D/g, "").slice(0, 6))} keyboardType="number-pad" placeholder="122002" testID="addr-pincode" /> : null}
      <Input label={t("House / flat number")} value={value.flat} onChangeText={set("flat")} placeholder="1204, Tower B" testID="addr-flat" />
      <Input label={t("Building, street and area")} value={value.address} onChangeText={set("address")} multiline placeholder="DLF Regal Gardens, Sector 90, Gurugram" testID="addr-address" />
      <Input label={t("Landmark (optional)")} value={value.landmark} onChangeText={set("landmark")} placeholder={t("Near the clubhouse")} testID="addr-landmark" />
      <View style={{ gap: space.sm }}>
        <T v="label">{t("Pin your exact location")}</T>
        <MapPicker pincode={value.pincode} value={pt} onChange={(p) => onChange({ ...value, lat: p.lat, lng: p.lng })} />
      </View>
    </View>
  );
}
