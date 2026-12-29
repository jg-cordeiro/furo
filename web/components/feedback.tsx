"use client";

import { useState } from "react";
import { post, RETRY } from "@/lib/post";
import type { FeedbackValue } from "@/lib/types";

const OPTIONS = [["more", "Quero mais disso"], ["less", "Menos disso"]] as const;

export function Feedback({ token, initial }: { token: string; initial: FeedbackValue }) {
  const [value, setValue] = useState<FeedbackValue>(initial);
  const [note, setNote] = useState("");

  async function choose(v: "more" | "less") {
    const before = value;
    const next = value === v ? null : v;
    setValue(next);
    const ok = await post(token, "feedback", { value: next });
    if (!ok) setValue(before);
    setNote(!ok ? RETRY : next ? "Anotado. Vale a partir da próxima edição." : "Tudo bem, desfiz.");
  }

  return (
    <section className="feedback" aria-label="O que achou do assunto">
      <div>
        {OPTIONS.map(([v, label]) => (
          <button key={v} className="pill" aria-pressed={value === v} onClick={() => choose(v)}>
            {label}
          </button>
        ))}
      </div>
      <p role="status">{note}</p>
    </section>
  );
}
