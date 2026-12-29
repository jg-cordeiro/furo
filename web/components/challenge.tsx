"use client";

import { useEffect, useState } from "react";
import { post } from "@/lib/post";
import { texts, type Language } from "@/lib/texts";
import type { Challenge as Data } from "@/lib/types";

const LETTERS = "ABC";
const MAX_POLLS = 40;

export function Challenge({ token, language }: { token: string; language: Language }) {
  const t = texts(language);
  const [data, setData] = useState<Data>({ status: "making" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let stop = false;
    let timer: ReturnType<typeof setTimeout>;
    const load = async (n: number) => {
      const d: Data | null = await fetch(`/api/stories/${token}/challenge`).then((r) => (r.ok ? r.json() : null)).catch(() => null);
      if (stop) return;
      if (d) setData(d);
      if (d && d.status !== "making") return;
      if (n >= MAX_POLLS) return setData({ status: "unavailable" });
      timer = setTimeout(() => load(n + 1), 5000);
    };
    void load(0);
    return () => {
      stop = true;
      clearTimeout(timer);
    };
  }, [token]);

  async function play(choice: number) {
    setBusy(true);
    setError("");
    const d = await post<Data>(token, "challenge", { choice });
    if (d) setData(d);
    else setError(t.retry);
    setBusy(false);
  }

  if (data.status !== "ready")
    return (
      <div className="waiting" role="status">
        <img src="/peek-thinking.svg" alt="" width={120} height={126} />
        <p>{data.status === "making" ? t.making : t.unavailable}</p>
      </div>
    );

  const { headlines, result } = data;
  return (
    <>
      <p className="lead">{result ? (result.correct ? t.caught : t.wasTrue(LETTERS[result.correct_index])) : t.howTo}</p>
      <ol className="cards">
        {headlines.map((h, i) => {
          const item = result?.items[i];
          return (
            <li key={h}>
              <button onClick={() => play(i)} disabled={busy || !!result} data-state={item && (item.fake ? "wrong" : "right")}>
                <span className="letter">{LETTERS[i]}</span>
                <span>{h}</span>
              </button>
              {item && (
                <p>
                  <strong>{item.fake ? t.isFake : t.isTrue}</strong> {item.context}{" "}
                  {item.url && <a href={item.url} target="_blank" rel="noopener noreferrer">{item.outlet}</a>}
                </p>
              )}
            </li>
          );
        })}
      </ol>
      <p className="result" role="status">{error || (result && t.score(result.score.right, result.score.played))}</p>
    </>
  );
}
