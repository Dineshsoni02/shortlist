import type { Metadata } from "next";
import { Shell } from "@/components/shell";
import { Compare } from "./compare";

export const metadata: Metadata = { title: "Compare" };

export default async function Page({ params }: PageProps<"/jobs/[id]/compare">) {
  const { id } = await params;
  return (
    <Shell>
      <Compare jobId={id} />
    </Shell>
  );
}
