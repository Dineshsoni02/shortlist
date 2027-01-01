import type { Metadata } from "next";
import { Shell } from "@/components/shell";
import { Requirements } from "./requirements";

export const metadata: Metadata = { title: "Requirements" };

export default async function Page({ params }: PageProps<"/jobs/[id]/requirements">) {
  const { id } = await params;
  return (
    <Shell>
      <Requirements jobId={id} />
    </Shell>
  );
}
