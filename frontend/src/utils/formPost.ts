import { Platform } from "react-native";
import * as ImagePicker from "expo-image-picker";

import { BACKEND_URL, loadToken } from "@/src/api";
import { uploadForm } from "@/src/utils/upload";

export type Photo = { uri: string; name: string; mimeType: string };

/** POST multipart form fields and an optional photo to our API. Throws an Error with a message fit to show the person. */
export async function postForm<T = any>(path: string, fields: Record<string, string> = {}, photo?: Photo | null, field = "file"): Promise<T> {
  const token = await loadToken();
  if (!token) throw new Error("Please sign in again.");
  const r = await uploadForm(`${BACKEND_URL}/api${path}`, { headers: { Authorization: `Bearer ${token}` }, fields, files: photo ? { [field]: photo } : {} });
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof body.detail === "string" ? body.detail : "Something went wrong. Please try again.");
  return body as T;
}

/** Open the camera for one photo. Returns null if cancelled. Sets `denied` when the person has blocked camera access for good. */
export async function takePhoto(opts: { front?: boolean } = {}): Promise<{ photo: Photo | null; denied: boolean }> {
  if (Platform.OS !== "web") {
    let perm = await ImagePicker.getCameraPermissionsAsync();
    if (!perm.granted && perm.canAskAgain) perm = await ImagePicker.requestCameraPermissionsAsync();
    if (!perm.granted) return { photo: null, denied: !perm.canAskAgain };
  }
  const res = await ImagePicker.launchCameraAsync({ mediaTypes: ["images"], quality: 0.6, ...(opts.front ? { cameraType: ImagePicker.CameraType.front } : {}) });
  if (res.canceled || !res.assets?.length) return { photo: null, denied: false };
  const a = res.assets[0];
  return { photo: { uri: a.uri, name: a.fileName ?? "photo.jpg", mimeType: a.mimeType ?? "image/jpeg" }, denied: false };
}

/** Same as postForm, with several named photos (for example a selfie and a before photo). Missing photos are skipped. */
export async function postFiles<T = any>(path: string, fields: Record<string, string>, files: Record<string, Photo | null | undefined>): Promise<T> {
  const token = await loadToken();
  if (!token) throw new Error("Please sign in again.");
  const picked = Object.fromEntries(Object.entries(files).filter(([, v]) => !!v)) as Record<string, Photo>;
  const r = await uploadForm(`${BACKEND_URL}/api${path}`, { headers: { Authorization: `Bearer ${token}` }, fields, files: picked });
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof body.detail === "string" ? body.detail : "Something went wrong. Please try again.");
  return body as T;
}

/** Pick one photo from the gallery. Returns null if cancelled. */
export async function pickPhoto(): Promise<Photo | null> {
  const res = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ["images"], quality: 0.7 });
  if (res.canceled || !res.assets?.length) return null;
  const a = res.assets[0];
  return { uri: a.uri, name: a.fileName ?? "photo.jpg", mimeType: a.mimeType ?? "image/jpeg" };
}

/** Pick several photos from the gallery at once (up to `limit`). Returns [] if cancelled. */
export async function pickPhotos(limit = 6): Promise<Photo[]> {
  const res = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ["images"], quality: 0.7, allowsMultipleSelection: true, selectionLimit: limit });
  if (res.canceled || !res.assets?.length) return [];
  return res.assets.slice(0, limit).map((a, i) => ({ uri: a.uri, name: a.fileName ?? `photo-${i + 1}.jpg`, mimeType: a.mimeType ?? "image/jpeg" }));
}
