import type { Metadata } from "next";
import { Instrument_Sans } from "next/font/google";
import { cookies } from "next/headers";
import "./globals.css";
import { Motion } from "./motion";

const instrument = Instrument_Sans({
  subsets: ["latin", "latin-ext"],
  axes: ["wdth"],
  variable: "--font-instrument",
});

export const metadata: Metadata = {
  title: { default: "shortlist", template: "%s | shortlist" },
  description: "A resume reading aid for recruiters. People make every decision.",
  robots: { index: false },
};

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  // Reading a cookie also makes every page dynamic, which the CSP nonce needs.
  const theme = (await cookies()).get("theme")?.value === "dark" ? "dark" : "light";
  return (
    <html lang="en" data-theme={theme} className={instrument.variable}>
      <body className="min-h-dvh antialiased">
        <Motion>{children}</Motion>
      </body>
    </html>
  );
}
