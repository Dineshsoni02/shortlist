import { expect, test } from "@playwright/test";
import { createJob } from "./helpers";
import { checkScreen } from "./screens";

test("S-E2E-02 a visitor tries it with one resume and leaves nothing behind", async ({ page }) => {
  test.setTimeout(120_000);
  await page.goto("/privacy");
  await expect(page.getByText("deleted 90 days after")).toBeVisible();
  await checkScreen(page, "privacy");
  await page.goto("/demo");
  await checkScreen(page, "demo");
  await page.getByRole("button", { name: "Start the demo" }).click();
  await expect(page.getByText(/Everything you add is deleted at/)).toBeVisible();
  await page.getByRole("button", { name: "Fill in a made-up job" }).click();
  await createJob(page, "Backend engineer, demo");
  await page.getByRole("button", { name: "Use a made-up one" }).click();
  await expect(page.getByRole("status")).toContainText("1 of 1 done");
  await checkScreen(page, "demo-resumes");

  const steps = page.getByRole("navigation", { name: "This job" });
  await steps.getByRole("link", { name: "Requirements" }).click();
  await page.getByRole("button", { name: /^Add: .*Python/ }).click();
  await page.getByRole("button", { name: /^Add: .*message queue/ }).click();
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await steps.getByRole("link", { name: "Ranking" }).click();
  await page.getByRole("link", { name: "Check resume 1" }).click();
  await page.getByRole("button", { name: "Confirm the text" }).click();
  await page.getByRole("link", { name: "Compare with the requirements" }).click();
  await expect(page.getByText(/Likely about this|Not verified/).first()).toBeVisible();
  await expect(page.getByText("Likely about this").first()).toBeVisible();
  await expect(page.getByRole("region", { name: "Requirements" })).not.toContainText("%");
  await checkScreen(page, "demo-evidence");

  await page.getByRole("button", { name: "End demo" }).click();
  await expect(page.getByText("The demo has ended")).toBeVisible();
  await page.goto("/");
  await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();
});
