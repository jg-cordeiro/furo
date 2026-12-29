"use client";

import { useEffect, useState } from "react";
import { post, RETRY } from "@/lib/post";
import type { Challenge as Data } from "@/lib/types";

const LETTERS = "ABC";
const MAX_POLLS = 40;

export function Challenge({ token }: { token: string }) {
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
    else setError(RETRY);
    setBusy(false);
  }

  if (data.status !== "ready")
    return (
      <div className="waiting" role="status">
        <img src="/peek-thinking.svg" alt="" width={120} height={126} />
        <p>{data.status === "making" ? "Estou montando o jogo de hoje. Leva um ou dois minutos." : "O jogo de hoje não saiu: faltou notícia que passasse na checagem."}</p>
      </div>
    );

  const { headlines, result } = data;
  return (
    <>
      <p className="lead">{result ? (result.correct ? "Você pegou a mentira." : `Essa era verdade. A falsa era a ${LETTERS[result.correct_index]}.`) : "Duas são verdade, uma não. Toque na mentira."}</p>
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
                  <strong>{item.fake ? "Falsa." : "Verdade."}</strong> {item.context}{" "}
                  {item.url && <a href={item.url} target="_blank" rel="noopener noreferrer">{item.outlet}</a>}
                </p>
              )}
            </li>
          );
        })}
      </ol>
      <p className="result" role="status">{error || (result && `Seu placar: ${result.score.right} de ${result.score.played}.`)}</p>
    </>
  );
}
