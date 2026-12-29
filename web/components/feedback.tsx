"use client";

import { useState } from "react";
import { post } from "@/lib/post";
import { texts, type Language } from "@/lib/texts";
import type { FeedbackValue } from "@/lib/types";

export function Feedback({ token, initial, language }: { token: string; initial: FeedbackValue; language: Language }) {
  const t = texts(language);
  const options = [["more", t.moreOfThis], ["less", t.lessOfThis]] as const;
  const [value, setValue] = useState<FeedbackValue>(initial);
  const [note, setNote] = useState("");

  async function choose(v: "more" | "less") {
    const before = value;
    const next = value === v ? null : v;
    setValue(next);
    const ok = await post(token, "feedback", { value: next });
    if (!ok) setValue(before);
    setNote(!ok ? t.retry : next ? t.noted : t.undone);
  }

  return (
    <section className="feedback" aria-label={t.about}>
      <div>
        {options.map(([v, label]) => (
          <button key={v} className="pill" aria-pressed={value === v} onClick={() => choose(v)}>
            {label}
          </button>
        ))}
      </div>
      <p role="status">{note}</p>
    </section>
  );
}
