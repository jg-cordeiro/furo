"use client";

import { useEffect } from "react";

const TICK = 1000;
const IDLE_AFTER = 45_000; // an open tab nobody touches is not reading
const SEND_EVERY = 10; // ticks

/** Measures reading, not page loads: link previews and robots never get here. Sends running totals, so repeats are harmless. */
export function Tracker({ token, words }: { token: string; words: number }) {
  useEffect(() => {
    const article = document.getElementById("article");
    const visit = Array.from(crypto.getRandomValues(new Uint8Array(12)), (b) => b.toString(16).padStart(2, "0")).join("");
    const totals = { visit, active: 0, scroll: 0, finished: false, source: false, back: false };
    const enough = Math.min(20, Math.max(4, words / 12)); // seconds; faster than this is scrolling, not reading
    let last = Date.now();
    let sent = "";

    const send = () => {
      const body = JSON.stringify(totals);
      if (totals.active < 1 || body === sent) return;
      sent = body;
      const url = `/api/stories/${token}/visit`;
      if (!navigator.sendBeacon?.(url, body)) void fetch(url, { method: "POST", body, keepalive: true }).catch(() => {});
    };
    const measure = () => {
      if (!article) return;
      const { top, height } = article.getBoundingClientRect();
      const read = Math.round(((window.innerHeight - top) / height) * 100);
      totals.scroll = Math.max(totals.scroll, Math.min(100, Math.max(0, read)));
    };
    const touch = () => {
      last = Date.now();
      measure();
    };
    const click = (e: Event) => {
      const kind = (e.target as Element).closest?.("[data-track]")?.getAttribute("data-track");
      if (kind !== "source" && kind !== "back") return;
      totals[kind] = true;
      totals.active = Math.max(1, totals.active);
      send();
    };
    const hide = () => document.visibilityState === "hidden" && send();

    let ticks = 0;
    const timer = setInterval(() => {
      if (document.visibilityState !== "visible" || Date.now() - last > IDLE_AFTER) return;
      totals.active += 1;
      const finished = totals.scroll >= 95 && totals.active >= enough;
      const news = finished && !totals.finished;
      totals.finished ||= finished;
      if (news || ++ticks % SEND_EVERY === 2) send();
    }, TICK);

    measure();
    window.addEventListener("scroll", touch, { passive: true });
    window.addEventListener("pointerdown", touch, { passive: true });
    window.addEventListener("pagehide", send);
    document.addEventListener("visibilitychange", hide);
    document.addEventListener("click", click, true);
    return () => {
      send();
      clearInterval(timer);
      window.removeEventListener("scroll", touch);
      window.removeEventListener("pointerdown", touch);
      window.removeEventListener("pagehide", send);
      document.removeEventListener("visibilitychange", hide);
      document.removeEventListener("click", click, true);
    };
  }, [token, words]);
  return null;
}
