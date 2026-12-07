import { Platform } from "react-native";
import { Redirect } from "expo-router";

import { useAuth } from "@/src/auth";
import { Loading } from "@/src/ui";

export default function Index() {
  const { ready, user, googleProfile } = useAuth();
  if (!ready) return <Loading />;
  if (googleProfile && !user) return <Redirect href="/auth/register" />;
  if (Platform.OS === "web" && !user) return <Redirect href="/offices" />;
  if (user?.role === "admin") return <Redirect href="/admin" />;
  if (user?.role === "partner") return <Redirect href="/partner" />;
  if (user && user.has_pin === false) return <Redirect href={{ pathname: "/settings", params: { setPin: "1" } }} />;
  return <Redirect href="/(tabs)/home" />;
}
