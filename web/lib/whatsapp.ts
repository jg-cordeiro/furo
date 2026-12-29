import "server-only";

/** Opens a chat with furo with the first message written. Sending it starts the welcome. */
export function chatUrl(text: string): string {
  const number = (process.env.WHATSAPP_NUMBER ?? "").replace(/\D/g, "");
  if (!number) throw new Error("Set WHATSAPP_NUMBER: every button on the landing page depends on it.");
  return `https://wa.me/${number}?text=${encodeURIComponent(text)}`;
}
