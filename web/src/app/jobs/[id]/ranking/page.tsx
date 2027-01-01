import type { Metadata } from "next";
import { Shell } from "@/components/shell";
import { Ranking } from "./ranking";

export const metadata: Metadata = { title: "Ranking" };

export default async function Page({ params }: PageProps<"/jobs/[id]/ranking">) {
  const { id } = await params;
  return (
    <Shell>
      <Ranking jobId={id} />
    </Shell>
  );
}
