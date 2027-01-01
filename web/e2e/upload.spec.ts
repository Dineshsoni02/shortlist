import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";
import { asFile, createJob, pdf, signIn } from "./helpers";

const unique = () => Math.random().toString(36).slice(2, 10);

test("uploading shows each file's own progress, and a bad file does not stop the others", async ({
  page,
}) => {
  await signIn(page);
  await createJob(page, `Upload ${unique()}`);
  await page.getByLabel("Resume files").setInputFiles([
    asFile("good-one.pdf", pdf(`Experience one ${unique()}`)),
    asFile("really-a-picture.pdf", Buffer.from("\x89PNG not a pdf")),
    asFile("good-two.pdf", pdf(`Experience two ${unique()}`)),
  ]);
  const bad = page.getByRole("listitem").filter({ hasText: "really-a-picture.pdf" });
  await expect(bad).toContainText("Not added");
  await expect(bad).toContainText("not a PDF or Word");
  await expect(page.getByRole("status")).toContainText("2 of 3 done, 1 needs attention");
  await page.reload();
  await expect(page.getByRole("listitem")).toHaveCount(2);
});

test("X-UI-02 sign in, create a job and upload using only the keyboard", async ({ page }) => {
  const focused = () =>
    page.evaluate(() => {
      const element = document.activeElement as HTMLElement;
      const style = getComputedStyle(element);
      return {
        name: element.textContent?.trim() || element.getAttribute("name") || element.tagName,
        visible: parseFloat(style.outlineWidth) > 0 && style.outlineStyle !== "none",
      };
    });
  async function tabTo(name: string | RegExp) {
    for (let i = 0; i < 25; i++) {
      await page.keyboard.press("Tab");
      const at = await focused();
      expect(at.visible, `focus must be visible on ${at.name}`).toBe(true);
      if (typeof name === "string" ? at.name === name : name.test(at.name)) return;
    }
    throw new Error(`could not reach ${name} with Tab`);
  }
  await page.goto("/sign-in");
  await tabTo("email");
  await page.keyboard.type(process.env.SEED_USER_EMAIL!);
  await tabTo("password");
  await page.keyboard.type(process.env.SEED_USER_PASSWORD!);
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Jobs", exact: true })).toBeVisible();

  const title = `Keyboard ${unique()}`;
  await tabTo("title");
  await page.keyboard.type(title);
  await tabTo("entitled");
  await page.keyboard.press("Space");
  await tabTo("Create job");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: title })).toBeVisible();

  await tabTo("Choose files");
  const chooser = page.waitForEvent("filechooser");
  await page.keyboard.press("Enter");
  await (await chooser).setFiles(asFile("keys.pdf", pdf(`Keyboard ${unique()}`)));
  await expect(page.getByRole("status")).toContainText("1 of 1 done");

  await page.keyboard.press("Control+k");
  await expect(page.getByRole("combobox")).toBeFocused();
  await page.keyboard.type("all jobs");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Jobs", exact: true })).toBeVisible();
});

test("X-UI-03 reduced motion: nothing moves and the flow still works", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await signIn(page);
  await createJob(page, `Still ${unique()}`);
  await page.evaluate(() => {
    const moved: string[] = [];
    Object.assign(window, { moved });
    const watch = () => {
      for (const element of document.querySelectorAll("li")) {
        const t = getComputedStyle(element).transform;
        if (t !== "none" && t !== "matrix(1, 0, 0, 1, 0, 0)") moved.push(t);
      }
      requestAnimationFrame(watch);
    };
    watch();
  });
  await page
    .getByLabel("Resume files")
    .setInputFiles([1, 2, 3].map((n) => asFile(`${n}.pdf`, pdf(`Reduced ${n} ${unique()}`))));
  await expect(page.getByRole("status")).toContainText("3 of 3 done");
  expect(await page.evaluate(() => (window as unknown as { moved: string[] }).moved)).toEqual([]);
  const running = await page.evaluate(
    () => document.getAnimations().filter((a) => a.playState === "running").length,
  );
  expect(running).toBe(0);
});

async function checkScreen(page: Page, name: string) {
  for (const theme of ["light", "dark"] as const) {
    await page.evaluate((t) => (document.documentElement.dataset.theme = t), theme);
    const wide = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(wide, `${name} ${theme} overflows sideways`).toBeLessThanOrEqual(0);
    const overlaps = await page.evaluate(() => {
      const boxes = [
        ...(document.querySelector("dialog[open]") ?? document).querySelectorAll<HTMLElement>(
          "a, button, input, textarea",
        ),
      ]
        .filter((e) => e.offsetParent && !e.closest(".sr-only") && !e.matches(".sr-only, [href='#main']"))
        .map((e) => ({ e, r: e.getBoundingClientRect() }));
      return boxes.flatMap((a, i) =>
        boxes
          .slice(i + 1)
          .filter(
            (b) =>
              !a.e.contains(b.e) &&
              a.r.left < b.r.right - 1 &&
              b.r.left < a.r.right - 1 &&
              a.r.top < b.r.bottom - 1 &&
              b.r.top < a.r.bottom - 1,
          )
          .map((b) => `${a.e.textContent} / ${b.e.textContent}`),
      );
    });
    expect(overlaps, `${name} ${theme}`).toEqual([]);
    const { violations } = await new AxeBuilder({ page }).analyze();
    const serious = violations.filter((v) => v.impact === "serious" || v.impact === "critical");
    expect(serious.map((v) => `${v.id}: ${v.nodes[0]?.html}`), `${name} ${theme}`).toEqual([]);
    await page.screenshot({
      path: `test-results/screens/${test.info().project.name}-${name}-${theme}.png`,
      fullPage: true,
    });
  }
}

test("X-UI-01 X-UI-04 every screen fits, in both themes, with no serious accessibility problem", async ({
  page,
}) => {
  await page.goto("/sign-in");
  await checkScreen(page, "sign-in");
  await signIn(page);
  await checkScreen(page, "jobs");
  await createJob(page, `Senior platform engineer, payments and reconciliation ${unique()}`);
  await checkScreen(page, "upload-empty");
  await page.getByLabel("Resume files").setInputFiles([
    asFile("a-really-long-file-name-that-somebody-exported-from-a-job-site-2026-final-v7.pdf", pdf(unique())),
    asFile("photo.pdf", Buffer.from("not a pdf at all")),
  ]);
  await expect(page.getByRole("status")).toContainText("1 of 2 done");
  await checkScreen(page, "upload");
  await page.keyboard.press("Control+k");
  await expect(page.getByRole("option").first()).toBeVisible();
  await checkScreen(page, "palette");
});

test("signed-out visitors are sent to sign in, and wrong details are explained", async ({ page }) => {
  await page.goto("/");
  await expect(page).toHaveURL(/sign-in/);
  await page.getByLabel("Work email").fill("nobody@demo.example");
  await page.getByLabel("Password").fill("wrong");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText("do not match")).toBeVisible();
});

test("the page sends a strict content security policy and no console errors", async ({ page }) => {
  const errors: string[] = [];
  page.on("console", (message) => message.type() === "error" && errors.push(message.text()));
  const response = await page.goto("/sign-in");
  const policy = response!.headers()["content-security-policy"];
  expect(policy).toContain("'nonce-");
  expect(policy).not.toContain("unsafe-inline");
  await signIn(page);
  expect(errors).toEqual([]);
});
