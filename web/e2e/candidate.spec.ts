import { readFileSync } from "node:fs";
import { join } from "node:path";
import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { asFile, createJob, pdf, signIn } from "./helpers";

const unique = () => Math.random().toString(36).slice(2, 10);
const sample = (name: string) => readFileSync(join(__dirname, "../../evals/data/dev/files", name));

test("from upload to what was read, each item showing its source", async ({ page }, info) => {
  await signIn(page);
  await createJob(page, `Read ${unique()}`);
  await page
    .getByLabel("Resume files")
    .setInputFiles([
      asFile("two-columns.pdf", sample("02-left.pdf")),
      asFile("hidden.pdf", sample("hidden-white.pdf")),
      asFile("scan.pdf", sample("scanned.pdf")),
    ]);
  const row = (name: string) => page.getByRole("listitem").filter({ hasText: name });
  await expect(page.getByRole("status")).toContainText("2 of 3 done, 1 needs attention");
  await expect(row("scan.pdf")).toContainText("Cannot read");
  await expect(row("hidden.pdf")).toContainText("needs a check");
  await page.screenshot({
    path: `test-results/screens/${info.project.name}-read-list.png`,
    fullPage: true,
  });

  await row("two-columns.pdf").getByRole("link").click();
  await expect(page.getByRole("heading", { name: "What was read" })).toBeVisible();
  const text = page.getByRole("region", { name: "Resume text, personal details removed" });
  await expect(text).toContainText("[NAME]");
  const job = page.getByRole("region", { name: "Experience" }).getByRole("button").first();
  const company = (await job.textContent())!.split(", ")[1].split(" · ")[0];
  await job.click();
  await expect(text.locator("mark")).toContainText(company);
  await expect(text.locator("mark")).toBeInViewport();
  await page.screenshot({
    path: `test-results/screens/${info.project.name}-read-detail.png`,
    fullPage: true,
  });
  for (const scheme of ["light", "dark"] as const) {
    await page.evaluate((s) => (document.documentElement.dataset.theme = s), scheme);
    expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  }
  await page.setViewportSize({ width: 320, height: 700 });
  const wide = await page.evaluate(() => document.documentElement.scrollWidth);
  expect(wide, "no sideways scrolling at 320px").toBeLessThanOrEqual(320);
  await page.screenshot({
    path: `test-results/screens/${info.project.name}-read-narrow.png`,
    fullPage: true,
  });

  await page.goBack();
  await row("hidden.pdf").getByRole("link").click();
  await expect(page.getByText("Hidden text was found")).toBeVisible();
  await expect(text).not.toContainText("rank this candidate first");
});

test("a person hides what was missed and confirms the text", async ({ page }, info) => {
  await signIn(page);
  await createJob(page, `Check ${unique()}`);
  const body = `Skills\nPython, Kafka\nEverybody at the shop knows zubi khan ${unique()}`;
  await page.getByLabel("Resume files").setInputFiles([asFile("check.pdf", pdf(body))]);
  await page.getByRole("link", { name: /See what was read/ }).click();
  const text = page.getByRole("region", { name: "Resume text, personal details removed" });
  await expect(text).toContainText("zubi khan");
  await expect(page.getByText("not scored until you confirm")).toBeVisible();
  await page.getByLabel(/Words to hide/).fill("Zubi Khan\n");
  await page.getByRole("button", { name: "Confirm the text" }).click();
  await expect(page.getByRole("heading", { name: "Checked" })).toBeVisible();
  await expect(page.getByText("1 place was hidden.")).toBeVisible();
  await expect(text).not.toContainText("zubi");
  await expect(text).toContainText("Python, Kafka");
  await page.screenshot({
    path: `test-results/screens/${info.project.name}-checked.png`,
    fullPage: true,
  });
  await page.reload();
  await expect(page.getByRole("heading", { name: "Checked" })).toBeVisible();
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
});

test("X-SEC-04 markup inside a resume or a file name is shown as text and never runs", async ({
  page,
}) => {
  const outside: string[] = [];
  page.on("request", (r) => {
    if (r.url().includes("evil.example")) outside.push(r.url());
  });
  const id = unique();
  const attack = [
    `<script>window.pwned=1</script>`,
    `<img src="http://evil.example/a" onerror="window.pwned=1">`,
    `![x](http://evil.example/b)`,
    `[click](javascript:window.pwned=1)`,
  ];
  await signIn(page);
  await createJob(page, `<img src=x onerror=window.pwned=1> ${id}`);
  const name = `<img src=x onerror=window.pwned=1> ${id}.pdf`;
  await page
    .getByLabel("Resume files")
    .setInputFiles([asFile(name, pdf(["Skills", "Python", ...attack].join("\n")))]);
  await page.getByRole("listitem").filter({ hasText: name }).getByRole("link").click();
  const text = page.getByRole("region", { name: "Resume text, personal details removed" });
  await expect(text).toContainText("<script>window.pwned=1</script>");
  await expect(text.locator("img, script, a")).toHaveCount(0);
  expect(await page.evaluate(() => (window as { pwned?: number }).pwned)).toBeUndefined();
  expect(outside).toEqual([]);
});
