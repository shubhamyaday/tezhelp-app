import React from "react";
import { View } from "react-native";

import { money as rupees } from "@/src/api";
import { useLoad } from "@/src/admin/useLoad";
import { downloadAuthed } from "@/src/admin/download";
import { monthLabel } from "@/src/admin/monthNav";
import { space, useTheme } from "@/src/theme";
import { Badge, Button, Card, Empty, ErrorView, Loading, T } from "@/src/ui";

export function InvoicesTab({ tick }: { tick: number }) {
  const { colors } = useTheme();
  const q = useLoad<any>("/office/invoices", [tick]);
  if (q.error) return <ErrorView message={q.error} onRetry={q.load} />;
  if (!q.data) return <Loading />;
  const d = q.data;
  return (
    <View style={{ gap: space.md }}>
      <View style={{ flexDirection: "row", gap: space.sm }}>
        <Card style={{ flex: 1 }}><T v="caption" color={colors.muted}>To pay</T><T v="h1">{rupees(d.outstanding)}</T></Card>
        <Card style={{ flex: 1 }}><T v="caption" color={colors.muted}>Overdue</T><T v="h1" color={d.overdue ? colors.error : colors.onSurface}>{rupees(d.overdue)}</T></Card>
      </View>
      {!d.invoices.length ? <Empty icon="file-text" title="No invoices yet" text="Your monthly GST invoice shows up here once it is issued." /> : d.invoices.map((i: any) => (
        <Card key={i.id} style={{ gap: 4 }} testID={`oinv-${i.id}`}>
          <View style={{ flexDirection: "row", gap: space.sm, alignItems: "center" }}>
            <T v="h3" style={{ flex: 1 }}>{monthLabel(i.month)}</T>
            <Badge label={i.status === "paid" ? "Paid" : i.overdue ? "Overdue" : "Due"} />
          </View>
          <T color={colors.muted}>{i.number} · {rupees(i.total)} incl. GST{i.balance ? ` · ${rupees(i.balance)} to pay` : ""}</T>
          {i.due_date && i.status === "issued" ? <T v="caption" color={colors.muted}>Due {i.due_date}</T> : null}
          <View style={{ flexDirection: "row" }}><Button small variant="light" icon="download" title="Download PDF" onPress={() => downloadAuthed(`/office/invoices/${i.id}/pdf`, `${(i.number || "invoice").replace(/\//g, "-")}.pdf`)} /></View>
        </Card>
      ))}
    </View>
  );
}
