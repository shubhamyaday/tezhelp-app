import React, { useEffect, useState } from "react";
import { Pressable, View } from "react-native";

import { api } from "@/src/api";
import { space, useTheme } from "@/src/theme";
import { Button, Card, Icon, Input, T, toast } from "@/src/ui";

export function Stars({ value, size = 16, onChange, testID }: { value: number; size?: number; onChange?: (n: number) => void; testID?: string }) {
  const { colors } = useTheme();
  return (
    <View style={{ flexDirection: "row", gap: onChange ? space.sm : 2 }} testID={testID}>
      {[1, 2, 3, 4, 5].map((n) => {
        const star = <Icon name="star" size={size} color={n <= value ? colors.warning : colors.border} />;
        return onChange ? (
          <Pressable key={n} testID={`${testID}-${n}`} onPress={() => onChange(n)} hitSlop={6} style={{ minWidth: 44, minHeight: 44, alignItems: "center", justifyContent: "center" }}>{star}</Pressable>
        ) : <View key={n}>{star}</View>;
      })}
    </View>
  );
}

// Rate a completed visit once; reviews are published after admin approval.
export default function ReviewCard({ bookingId }: { bookingId: string }) {
  const { colors } = useTheme();
  const [review, setReview] = useState<any>(undefined);
  const [rating, setRating] = useState(0);
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => { api(`/bookings/${bookingId}/review`).then(setReview).catch(() => setReview(null)); }, [bookingId]);

  if (review === undefined) return null;
  if (review) {
    return (
      <Card tone="sage" testID="review-submitted" style={{ gap: space.sm }}>
        <T v="h3">Your rating</T>
        <Stars value={review.rating} />
        {review.comment ? <T v="small">{review.comment}</T> : null}
        <T v="caption" color={colors.muted}>{review.status === "approved" ? "Published — thank you!" : review.status === "hidden" ? "Thanks for your feedback." : "Thanks! It will appear once our team reviews it."}</T>
      </Card>
    );
  }
  const submit = async () => {
    setBusy(true);
    try {
      setReview(await api(`/bookings/${bookingId}/review`, { body: { rating, comment } }));
      toast("Thanks for rating your visit");
    } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  return (
    <Card testID="review-form" style={{ gap: space.md }}>
      <T v="h3">How was your visit?</T>
      <Stars value={rating} size={28} onChange={setRating} testID="review-star" />
      <Input testID="review-comment" label="Tell others about it (optional)" value={comment} onChangeText={setComment} multiline maxLength={600} />
      <Button testID="review-submit-button" title="Submit rating" disabled={!rating} loading={busy} onPress={submit} />
    </Card>
  );
}
