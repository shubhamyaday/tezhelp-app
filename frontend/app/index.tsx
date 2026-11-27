import { Redirect } from "expo-router";

import { useAuth } from "@/src/auth";
import { Loading } from "@/src/ui";

export default function Index() {
  const { ready, user } = useAuth();
  if (!ready) return <Loading />;
  if (user?.role === "admin") return <Redirect href="/admin" />;
  return <Redirect href="/(tabs)/home" />;
}
