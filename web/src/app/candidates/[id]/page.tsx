import type { Metadata } from "next";
import { Shell } from "@/components/shell";
import { CandidateDetail } from "./detail";

export const metadata: Metadata = { title: "What was read" };

export default async function CandidatePage({ params }: PageProps<"/candidates/[id]">) {
  const { id } = await params;
  return (
    <Shell>
      <CandidateDetail id={id} />
    </Shell>
  );
}
