import { Signup } from "@/components/signup";
import { chatUrl } from "@/lib/whatsapp";
import styles from "./landing.module.css";

export default function Home() {
  return (
    <main className={styles.landing}>
      <img className={styles.logo} src="/logo.svg" alt="furo" width={262} height={145} />
      <div className={styles.center}>
        <Signup chat={chatUrl("Oi, furo!")} />
      </div>
    </main>
  );
}
