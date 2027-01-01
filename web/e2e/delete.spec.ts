import { expect, test } from "@playwright/test";
import { asFile, createJob, pdf, signIn } from "./helpers";
import { checkScreen } from "./screens";

const unique = () => Math.random().toString(36).slice(2, 10);

test("X-PRV-01 a recruiter downloads the original, deletes a resume, then the job", async ({
  page,
}) => {
  await signIn(page);
  const title = `Delete ${unique()}`;
  await createJob(page, title);
  await page
    .getByLabel("Resume files")
    .setInputFiles([
      asFile("one.pdf", pdf(`Skills\nPython ${unique()}`)),
      asFile("two.pdf", pdf(`Skills\nKafka ${unique()}`)),
    ]);
  await expect(page.getByRole("status")).toContainText("2 of 2 done");
  await page
    .getByRole("link", { name: /See what was read/ })
    .first()
    .click();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download the original" }).click();
  expect((await download).suggestedFilename()).toBe("resume.pdf");

  await page.getByRole("button", { name: "Delete this resume" }).click();
  await checkScreen(page, "delete");
  await page.getByRole("button", { name: "Keep" }).click();
  await page.getByRole("button", { name: "Delete this resume" }).click();
  await page.getByRole("button", { name: "Delete for good" }).click();
  await expect(page.getByRole("status")).toContainText("1 of 1 done");

  await page.getByRole("button", { name: "Delete this job" }).click();
  await page.getByRole("button", { name: "Delete for good" }).click();
  await expect(page.getByRole("heading", { name: "Jobs", exact: true })).toBeVisible();
  await expect(page.getByRole("link", { name: title })).toHaveCount(0);
});
