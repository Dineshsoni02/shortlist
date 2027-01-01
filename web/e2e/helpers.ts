import { expect, type Page } from "@playwright/test";

export async function signIn(page: Page) {
  await page.goto("/sign-in");
  await page.getByLabel("Work email").fill(process.env.SEED_USER_EMAIL!);
  await page.getByLabel("Password").fill(process.env.SEED_USER_PASSWORD!);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Jobs", exact: true })).toBeVisible();
}

export async function createJob(page: Page, title: string) {
  await page.getByLabel("Title", { exact: true }).fill(title);
  await page.getByLabel(/I am entitled/).check();
  await page.getByRole("button", { name: "Create job" }).click();
  await expect(page.getByRole("heading", { name: title })).toBeVisible();
}

/** A minimal one-page PDF with the given lines. */
export function pdf(text: string): Buffer {
  const lines = text.split("\n").map((l) => `(${l.replace(/[\\()]/g, "\\$&")}) Tj T*`);
  const stream = `BT /F1 12 Tf 16 TL 50 750 Td ${lines.join(" ")} ET`;
  const objects = [
    "<</Type/Catalog/Pages 2 0 R>>",
    "<</Type/Pages/Kids[3 0 R]/Count 1>>",
    "<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
    `<</Length ${stream.length}>>stream\n${stream}\nendstream`,
    "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
  ];
  let body = "%PDF-1.4\n";
  const offsets = objects.map((object, i) => {
    const at = body.length;
    body += `${i + 1} 0 obj${object}endobj\n`;
    return at;
  });
  const table = offsets.map((o) => `${String(o).padStart(10, "0")} 00000 n \n`).join("");
  const size = objects.length + 1;
  body += `xref\n0 ${size}\n0000000000 65535 f \n${table}trailer<</Size ${size}/Root 1 0 R>>\nstartxref\n${body.length}\n%%EOF`;
  return Buffer.from(body, "latin1");
}

export const asFile = (name: string, buffer: Buffer) => ({
  name,
  mimeType: "application/octet-stream",
  buffer,
});
