"use client";

import { useState } from "react";
import styles from "@/app/landing.module.css";

const OPTIONS = ["carona", "socos", "abraços"];
const ANSWER = 1;

/** The product's own first game, played right in the headline. */
export function HeroGame() {
  const [choice, setChoice] = useState<number | null>(null);
  const played = choice !== null;
  const peek = !played ? "peek-hello" : choice === ANSWER ? "peek-correct" : "peek-wrong";
  return (
    <div className={styles.game} data-played={played}>
      <div className={styles.sun} aria-hidden="true">
        <img src={`/${peek}.svg`} alt="" width={400} height={420} />
      </div>
      <p className={styles.headline}>
        Polvos dão {played ? <mark>{OPTIONS[ANSWER]}</mark> : <span className={styles.hole} role="img" aria-label="palavra que falta" />} <span>em peixes</span>
      </p>
      <div className={styles.play}>
        {!played && (
          <>
            <p id="prompt">Notícia real, com um furo. O que falta?</p>
            <div className={styles.options} role="group" aria-labelledby="prompt">
              {OPTIONS.map((o, i) => (
                <button key={o} onClick={() => setChoice(i)}>{o}</button>
              ))}
            </div>
          </>
        )}
        <p role="status">
          {played && (
            <>
              <strong>{choice === ANSWER ? "Na mosca." : "Não foi dessa vez."}</strong> Pesquisadores filmaram a cena no Mar Vermelho. Fonte:{" "}
              <a href="https://www.livescience.com/amp/octopuses-punch-fish.html" target="_blank" rel="noopener noreferrer">Live Science</a>
            </>
          )}
        </p>
      </div>
    </div>
  );
}
