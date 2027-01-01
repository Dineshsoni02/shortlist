import type { Metadata } from "next";
import { Shell } from "@/components/shell";
import { Jobs } from "./jobs";

export const metadata: Metadata = { title: "Jobs" };

export default function HomePage() {
  return (
    <Shell>
      <Jobs />
    </Shell>
  );
}
