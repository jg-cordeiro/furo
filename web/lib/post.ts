export async function post<T>(token: string, action: string, body: unknown): Promise<T | null> {
  try {
    const r = await fetch(`/api/stories/${token}/${action}`, { method: "POST", body: JSON.stringify(body) });
    if (!r.ok) return null;
    return r.status === 204 ? ({} as T) : await r.json();
  } catch {
    return null;
  }
}

export const RETRY = "Não consegui registrar. Tente de novo.";
