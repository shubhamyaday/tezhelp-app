import { Platform } from "react-native";
import { Redirect } from "expo-router";

import { useAuth } from "@/src/auth";
import { Loading } from "@/src/ui";

/** Customers book, Laundry Pros work their jobs, admins run the day. Everyone else sees the welcome page. */
export default function Index() {
  const { ready, user } = useAuth();
  if (!ready) return <Loading />;
  if (user?.role === "admin") return <Redirect href="/admin" />;
  if (user?.role === "pro") return <Redirect href="/pro" />;
  if (user?.role === "customer") return <Redirect href="/home" />;
  return <Redirect href={Platform.OS === "web" ? "/welcome" : "/auth/login"} />;         // the phone app opens on login and create account; the website keeps its welcome page
}
