import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

/** Nothing sticks out or overlaps, no serious axe finding, and a picture to look at. */
export async function checkScreen(page: Page, name: string) {
  await page.evaluate(() => window.scrollTo(0, 0));
  // Invalid HTML: a browser may move the dialog, and React reports it only in development.
  await expect(page.locator("p dialog, p div"), `${name} has a box in a paragraph`).toHaveCount(0);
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
        .filter(
          (e) =>
            e.offsetParent &&
            e.checkVisibility({ contentVisibilityAuto: true }) && // not inside closed details
            !e.closest(".sr-only, .sticky") &&
            !e.matches(".sr-only, [href='#main']"),
        )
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
    expect(
      serious.map((v) => `${v.id}: ${v.nodes[0]?.html}`),
      `${name} ${theme}`,
    ).toEqual([]);
    await page.screenshot({
      path: `test-results/screens/${test.info().project.name}-${name}-${theme}.png`,
      fullPage: true,
    });
  }
}
