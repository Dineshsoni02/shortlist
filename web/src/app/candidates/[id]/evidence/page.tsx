import type { Metadata } from "next";
import { Shell } from "@/components/shell";
import { Evidence } from "./evidence";

export const metadata: Metadata = { title: "Evidence" };

export default async function Page({ params }: PageProps<"/candidates/[id]/evidence">) {
  const { id } = await params;
  return (
    <Shell>
      <Evidence id={id} />
    </Shell>
  );
}
