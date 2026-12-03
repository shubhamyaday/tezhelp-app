import React, { useState } from "react";
import { Switch, View } from "react-native";

import { api, fmtDate } from "@/src/api";
import { space, useTheme } from "@/src/theme";
import { Button, Card, Input, T, toast } from "@/src/ui";

/** Suspend, blacklist or restore a partner. A suspended partner is signed out at once and their unstarted jobs are handed back. */
export default function BanCard({ p, onDone }: { p: any; onDone: () => void }) {
  const { colors } = useTheme();
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [bl, setBl] = useState(false);
  const [busy, setBusy] = useState(false);
  const run = async (path: string, body: any, ok: string) => {
    setBusy(true);
    try { const r = await api(`/admin/partners/${p.id}/${path}`, { method: "POST", body }); toast(r.released || r.live || r.crew_suspended ? `${ok}. ${r.released || 0} job(s) handed back, ${r.live || 0} under way, ${r.crew_suspended || 0} crew suspended.` : ok); setOpen(false); setReason(""); onDone(); }
    catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  if (p.status === "banned") {
    return (
      <Card tone="sage" style={{ gap: space.sm, borderLeftWidth: 4, borderLeftColor: colors.error }} testID="partner-ban-card">
        <T v="h3" color={colors.error}>Suspended</T>
        <T v="small">{p.ban?.reason}</T>
        <T v="caption" color={colors.muted}>{p.ban?.at ? fmtDate(p.ban.at.slice(0, 10)) : ""}{p.ban?.blacklist ? " · number blacklisted" : ""}{p.ban?.via_vendor ? " · because their vendor was suspended" : ""}</T>
        <Button small title="Restore access" loading={busy} onPress={() => run("unban", { note: "" }, "Access restored")} testID="partner-unban" style={{ alignSelf: "flex-start" }} />
      </Card>
    );
  }
  return (
    <Card style={{ gap: space.sm }} testID="partner-ban-card">
      <T v="h3">Suspend or blacklist</T>
      {!open ? <Button small variant="danger" title="Suspend this partner" onPress={() => setOpen(true)} testID="partner-ban-open" style={{ alignSelf: "flex-start" }} /> : (
        <View style={{ gap: space.sm }}>
          <T v="small" color={colors.muted}>They are signed out immediately. Jobs that haven't started go back to be reassigned; jobs already under way are flagged for you.{p.type === "vendor" ? " Their crew are suspended too." : ""}</T>
          <Input label="Reason (kept on record)" value={reason} onChangeText={setReason} maxLength={300} testID="partner-ban-reason" />
          <View style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
            <T style={{ flex: 1 }}>Also blacklist this mobile number</T>
            <Switch value={bl} onValueChange={setBl} trackColor={{ true: colors.brandPrimary, false: colors.border }} />
          </View>
          <View style={{ flexDirection: "row", gap: space.sm }}>
            <Button small variant="danger" title="Suspend" disabled={reason.trim().length < 5} loading={busy} onPress={() => run("ban", { reason: reason.trim(), blacklist: bl }, "Suspended")} testID="partner-ban-confirm" />
            <Button small variant="ghost" title="Cancel" onPress={() => setOpen(false)} />
          </View>
        </View>
      )}
    </Card>
  );
}
