import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Challenge } from "@/components/challenge";
import { getStory } from "@/lib/api";

export const metadata: Metadata = { title: "Qual é a falsa? | furo" };

export default async function ChallengePage({ params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  if (!(await getStory(token))) notFound();
  return (
    <main className="page">
      <header className="top">
        <img src="/logo.svg" alt="furo" width={112} height={62} />
      </header>
      <h1>Qual é a falsa?</h1>
      <Challenge token={token} />
      <nav aria-label="Voltar">
        <Link href={`/n/${token}`} prefetch={false}>Voltar para a notícia</Link>
      </nav>
    </main>
  );
}
