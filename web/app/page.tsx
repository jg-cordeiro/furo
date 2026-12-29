import Image from "next/image";
import { HeroGame } from "@/components/hero-game";
import { chatUrl } from "@/lib/whatsapp";
import styles from "./landing.module.css";

const TOPICS = [
  ["ai", "Inteligência artificial"], ["science", "Ciência"], ["sports", "Esporte"],
  ["culture", "Cultura"], ["brazil", "Brasil"], ["tech", "Tecnologia"],
];

export default function Home() {
  const chat = chatUrl("Oi, furo!");
  return (
    <>
      <main>
        <section className={styles.hero}>
          <header className={styles.top}>
            <img src="/logo.svg" alt="furo" width={262} height={145} />
          </header>
          <HeroGame />
          <div className={styles.pitch}>
            <h1>O furo é seu jornaleiro no WhatsApp. Traz as notícias que importam para você e apura o que te mandarem.</h1>
            <a className={styles.cta} href={chat}>Começar no WhatsApp</a>
          </div>
        </section>

        <section className={styles.topics}>
          <div className={styles.copy}>
            <h2>Você diz o assunto. Ele traz a notícia.</h2>
            <p>De manhã chegam até três, com um resumo curto. Gostou de uma? Abra e leia inteira, sempre com a fonte. O furo presta atenção no que você lê e acerta melhor a pauta do dia seguinte.</p>
          </div>
          <ul className={styles.reel} tabIndex={0} aria-label="Assuntos">
            {TOPICS.map(([file, name]) => (
              <li key={file}><Image src={`/topics/${file}.png`} alt={name} width={1080} height={1080} sizes="(min-width: 60rem) 22rem, 70vw" /></li>
            ))}
          </ul>
        </section>

        <section className={styles.check}>
          <div className={styles.copy}>
            <h2>Recebeu algo estranho? Encaminhe.</h2>
            <p>Pode ser texto, print ou áudio. O furo procura as fontes e responde se é verdade, mentira ou se falta contexto. Quando ninguém sabe ainda, ele diz isso e volta quando souber.</p>
          </div>
          <figure>
            <blockquote>“O WhatsApp vai começar a cobrar de quem não encaminhar esta mensagem para dez contatos”</blockquote>
            <figcaption>
              <img src="/sign-false.svg" alt="" width={72} height={72} />
              <strong>Falso</strong>
              <span>É uma corrente antiga.</span>
            </figcaption>
          </figure>
        </section>
      </main>

      <footer className={styles.end}>
        <h2>A próxima edição pode ser a sua.</h2>
        <a className={styles.cta} href={chat}>Começar no WhatsApp</a>
        <p>Para dar um tempo, é só escrever “parar”. O furo registra o que você lê e conta para ele, e usa isso para escolher as suas notícias.</p>
        <p>Feito por João e Gervásio.</p>
      </footer>
    </>
  );
}
