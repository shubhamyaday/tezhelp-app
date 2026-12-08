import { Platform } from "react-native";

import { BACKEND_URL, loadToken } from "@/src/api";
import { toast } from "@/src/ui";

/** Fetch a signed-in file (a PDF, say) and save it. Web only; on phones the person is pointed to the web dashboard. */
export async function downloadAuthed(path: string, filename: string) {
  if (Platform.OS !== "web") return toast("Open the web dashboard to download this file.", "error");
  try {
    const token = await loadToken();
    const r = await fetch(`${BACKEND_URL}/api${path}`, { headers: { Authorization: `Bearer ${token}` } });
    if (!r.ok) { const b = await r.json().catch(() => ({})); throw new Error(typeof b.detail === "string" ? b.detail : "Could not make the file"); }
    const url = URL.createObjectURL(await r.blob());
    const a = document.createElement("a");
    a.href = url; a.download = filename; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
  } catch (e: any) { toast(e.message, "error"); }
}
