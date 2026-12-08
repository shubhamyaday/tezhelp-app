import { useEffect, useState } from "react";

import { api } from "@/src/api";

/** Load a path on mount and whenever `deps` change. `load()` fetches again. */
export function useLoad<T>(path: string, deps: any[]) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const load = async () => {
    setError("");
    try { setData(await api(path)); } catch (e: any) { setError(e.message); }
  };
  useEffect(() => { load(); }, deps); // eslint-disable-line react-hooks/exhaustive-deps
  return { data, error, load, setData };
}
