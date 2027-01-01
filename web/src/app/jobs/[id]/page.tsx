import type { Metadata } from "next";
import { Shell } from "@/components/shell";
import { Resumes } from "./resumes";

export const metadata: Metadata = { title: "Resumes" };

export default async function JobPage({ params }: PageProps<"/jobs/[id]">) {
  const { id } = await params;
  return (
    <Shell>
      <Resumes jobId={id} />
    </Shell>
  );
}
