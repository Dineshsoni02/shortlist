import { About } from "./api";

/** Read on the server for the public pages. Null when the API is down: they still show. */
export async function getAbout(): Promise<About | null> {
  const base = process.env.API_URL ?? "http://127.0.0.1:8020";
  try {
    const reply = await fetch(`${base}/api/about`, {
      cache: "no-store",
      signal: AbortSignal.timeout(2000),
    });
    return About.parse(await reply.json());
  } catch {
    return null;
  }
}
