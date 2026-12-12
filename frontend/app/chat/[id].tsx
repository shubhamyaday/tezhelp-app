import React from "react";
import { View } from "react-native";
import { Redirect, useLocalSearchParams } from "expo-router";

import { useAuth } from "@/src/auth";
import { ChatScreen } from "@/src/laundry/chat";
import { useTheme } from "@/src/theme";

export default function ChatRoute() {
  const { colors } = useTheme();
  const { id } = useLocalSearchParams<{ id: string }>();
  const { user, ready } = useAuth();
  if (!ready) return <View style={{ flex: 1, backgroundColor: colors.surface }} />;
  if (!user) return <Redirect href={{ pathname: "/auth/login", params: { next: `/chat/${id}` } }} />;
  return <ChatScreen id={String(id)} />;
}
