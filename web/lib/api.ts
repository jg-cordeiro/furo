import "server-only";
import { cache } from "react";
import type { Story } from "./types";

const TOKEN = /^[\w-]{20,64}$/;

/** Calls the Python server. The secret stays here, on the server side. */
export async function callFuro(token: string, path = "", init: RequestInit = {}): Promise<Response> {
  if (!TOKEN.test(token)) return new Response(null, { status: 404 });
  const base = (process.env.FURO_API_URL ?? "").replace(/\/$/, "");
  return fetch(`${base}/api/stories/${token}${path}`, {
    ...init,
    cache: "no-store",
    headers: { "content-type": "application/json", authorization: `Bearer ${process.env.SITE_SECRET ?? ""}` },
    signal: AbortSignal.timeout(20_000), // the Sprite may be waking up
  });
}

export const getStory = cache(async (token: string): Promise<Story | null> => {
  const r = await callFuro(token);
  if (r.status === 404) return null;
  if (!r.ok) throw new Error(`furo answered ${r.status}`);
  return r.json();
});
