import { Platform } from "react-native";
import { Redirect } from "expo-router";

import { useAuth } from "@/src/auth";
import { Loading } from "@/src/ui";

/** TezHelp is for offices only. Partners and admins sign in; everyone else sees the offices page (web) or the sign-in screen (app). */
export default function Index() {
  const { ready, user } = useAuth();
  if (!ready) return <Loading />;
  if (user?.role === "admin") return <Redirect href="/admin" />;
  if (user?.role === "partner") return <Redirect href="/partner" />;
  if (user?.role === "client") return <Redirect href="/office" />;
  return <Redirect href={Platform.OS === "web" ? "/offices" : "/auth/login"} />;
}
