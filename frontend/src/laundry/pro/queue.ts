import { postFiles, Photo } from "@/src/utils/formPost";
import { storage } from "@/src/utils/storage";

/** Steps tapped while offline wait here and are sent, in order, when the connection is back. The server ignores a repeat of the same client_event_id. */
const KEY = "ld_queue";
type Item = { jid: string; fields: Record<string, string>; photoUri?: string; photoName?: string };

export const eventId = () => `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 8)}`;

async function read(): Promise<Item[]> { try { return JSON.parse(String(await storage.getItem(KEY, "[]"))) as Item[]; } catch { return []; } }
const write = (q: Item[]) => storage.setItem(KEY, JSON.stringify(q));

export async function sendStep(jid: string, fields: Record<string, string>, photo?: Photo | null): Promise<{ sent: boolean; job?: any }> {
  const body = { ...fields, client_event_id: fields.client_event_id || eventId() };
  try {
    const job = await postFiles(`/laundry/pro/jobs/${jid}/step`, body, { photo });
    return { sent: true, job };
  } catch (e: any) {
    if (!/offline/i.test(e?.message || "") && !/Failed to fetch|Network/i.test(e?.message || "")) throw e;
    const q = await read();
    q.push({ jid, fields: body, photoUri: photo?.uri, photoName: photo?.name });
    await write(q);
    return { sent: false };
  }
}

export async function flushQueue(): Promise<number> {
  const q = await read();
  const left: Item[] = [];
  let sent = 0;
  for (const it of q) {
    try {
      await postFiles(`/laundry/pro/jobs/${it.jid}/step`, it.fields, { photo: it.photoUri ? { uri: it.photoUri, name: it.photoName || "photo.jpg", mimeType: "image/jpeg" } : null });
      sent++;
    } catch (e: any) {
      if (/offline|Failed to fetch|Network/i.test(e?.message || "")) { left.push(it); } // still offline: keep it
      // any other error (the step was already done, say): drop it, the job screen shows the truth
    }
  }
  await write(left);
  return sent;
}

export async function queued(): Promise<number> { return (await read()).length; }
