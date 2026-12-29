"use client";

import { useState } from "react";
import { post, RETRY } from "@/lib/post";
import type { Quiz as QuizData, QuizResult } from "@/lib/types";

export function Quiz({ token, quiz }: { token: string; quiz: QuizData }) {
  const [result, setResult] = useState<QuizResult | null>(quiz.result);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function play(choice: number) {
    setBusy(true);
    setError("");
    const r = await post<QuizResult>(token, "quiz", { choice });
    if (r) setResult(r);
    else setError(RETRY);
    setBusy(false);
  }

  return (
    <section className="quiz" aria-labelledby="quiz-title">
      <h2 id="quiz-title">Manchete furada</h2>
      <p className="gap">
        {quiz.before}{" "}
        {result ? <mark>{quiz.options[result.correct_index]}</mark> : <span className="hole" role="img" aria-label="palavra que falta" />}{" "}
        {quiz.after}
      </p>
      <div className="options">
        {quiz.options.map((o, i) => (
          <button key={o} onClick={() => play(i)} disabled={busy || !!result} data-state={result && (i === result.correct_index ? "right" : i === result.choice ? "wrong" : "off")}>
            {o}
          </button>
        ))}
      </div>
      <p className="result" role="status">
        {error || (result && (result.correct ? "Na mosca." : `Não foi dessa vez. Era “${quiz.options[result.correct_index]}”.`))}
        {result?.score && ` Seu placar: ${result.score.right} de ${result.score.played}.`}
      </p>
    </section>
  );
}
