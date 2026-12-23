// Smoke tests for stanislavkazanov.com, run on desktop and phone viewports
// (see playwright.config.js) against scripts/serve.mjs, which sends the production headers.
import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { averageLuma } from "./png.js";

const AXE_TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"];

// Stay offline: the analytics beacon gets an empty script, anything else external is blocked.
// The route is on the context, so it also covers frames from other sites (the YouTube player
// runs in its own process, where a page-level route does not reach).
test.beforeEach(async ({ context }) => {
  await context.route(/^https?:\/\/(?!127\.0\.0\.1)/, (route) =>
    route.request().url().startsWith("https://static.cloudflareinsights.com/")
      ? route.fulfill({ status: 200, contentType: "text/javascript", body: "" })
      : route.abort()
  );
});

// Collects console errors, uncaught exceptions and CSP violations, including violations of
// the report-only policy (Trusted Types): locally there is nothing but the site's own code,
// so the site itself must keep to it.
async function watch(page) {
  const problems = [];
  page.on("console", (message) => {
    if (message.type() === "error" || message.type() === "warning") problems.push(`${message.type()}: ${message.text()}`);
  });
  page.on("pageerror", (error) => problems.push(`exception: ${error.message}`));
  await page.addInitScript(() => {
    document.addEventListener("securitypolicyviolation", (e) => {
      console.error(`CSP violation (${e.disposition}): ${e.violatedDirective} ${e.blockedURI}`);
    });
  });
  return problems;
}

for (const colorScheme of ["light", "dark"]) {
  test(`home page in ${colorScheme} mode: no errors, no CSP violations, no accessibility violations`, async ({ page }) => {
    const problems = await watch(page);
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    const response = await page.goto("/");
    expect(response.status()).toBe(200);
    const axe = await new AxeBuilder({ page }).withTags(AXE_TAGS).analyze();
    expect(axe.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`)).toEqual([]);
    expect(problems).toEqual([]);
  });

  test(`top bar is dark at the top of the page in ${colorScheme} mode`, async ({ page }) => {
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    await page.goto("/");
    // An empty stretch of the bar between the logo and the next item in the same row.
    const clip = await page.evaluate(() => {
      const mark = document.querySelector(".mark").getBoundingClientRect();
      const next = [document.querySelector(".topbar nav"), document.querySelector(".topbar .btn")]
        .map((el) => el.getBoundingClientRect())
        .filter((r) => r.top < mark.bottom && r.left > mark.right)
        .sort((a, b) => a.left - b.left)[0];
      return { x: mark.right + 8, y: 2, width: Math.max(8, next.left - mark.right - 16), height: Math.min(30, mark.bottom) };
    });
    const luma = averageLuma(await page.screenshot({ clip }));
    expect(luma, "the bar should be navy like the hero, not grey").toBeLessThan(35);
  });
}

test("no horizontal scrolling", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(0);
});

test("name and the first button are visible without scrolling", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  const box = await page.evaluate(() => ({
    h1: document.querySelector("h1").getBoundingClientRect().bottom,
    cta: document.querySelector(".hero .cta .btn").getBoundingClientRect().bottom,
    viewport: window.innerHeight,
  }));
  expect(box.h1).toBeLessThanOrEqual(box.viewport);
  expect(box.cta).toBeLessThanOrEqual(box.viewport);
});

test("navigation links are easy to tap and fit without a cut-off fade", async ({ page }, testInfo) => {
  await page.goto("/");
  const heights = await page.locator(".nav a").evaluateAll((links) => links.map((a) => a.getBoundingClientRect().height));
  for (const height of heights) expect(height).toBeGreaterThanOrEqual(40);
  await expect(page.locator(".topbar nav")).not.toHaveAttribute("data-overflow", "");
  if (testInfo.project.name !== "desktop") {
    // On a very narrow screen the bar scrolls sideways and shows the fade.
    await page.setViewportSize({ width: 320, height: 640 });
    await expect(page.locator(".topbar nav")).toHaveAttribute("data-overflow", "");
  }
});

test("the menu highlights the section in view", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  await page.locator("#media h2").scrollIntoViewIfNeeded();
  await page.evaluate(() => document.getElementById("media").scrollIntoView({ block: "start" }));
  await expect(page.locator('.nav a[href="#media"]')).toHaveAttribute("aria-current", "location");
});

test("the skip link is the first focus stop and becomes visible", async ({ page, isMobile }) => {
  test.skip(isMobile, "keyboard test runs on desktop");
  await page.goto("/");
  await page.keyboard.press("Tab");
  const skip = page.locator(".skip");
  await expect(skip).toBeFocused();
  expect((await skip.boundingBox()).y).toBeGreaterThanOrEqual(0);
});

test("the video loads from youtube-nocookie only after a click", async ({ page }) => {
  const problems = await watch(page);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  await expect(page.locator(".video iframe")).toHaveCount(0);
  await page.locator(".video-poster").click();
  const frame = page.locator(".video iframe");
  await expect(frame).toHaveAttribute("src", /^https:\/\/www\.youtube-nocookie\.com\/embed\/2pl-_NY-0y8\?/);
  await expect(frame).toHaveAttribute("sandbox", "allow-scripts allow-same-origin allow-presentation allow-popups allow-popups-to-escape-sandbox");
  await expect(frame).toBeFocused();
  const box = await page.locator(".video").boundingBox();
  expect(box.width / box.height, "the player is 16:9 on every screen").toBeCloseTo(16 / 9, 1);
  expect(problems.filter((p) => p.includes("CSP violation"))).toEqual([]);
});

test("the play button is round and inside the video card on narrow phones", async ({ page }) => {
  for (const width of [320, 360, 390, 430]) {
    await page.setViewportSize({ width, height: 844 });
    await page.goto("/");
    const card = await page.locator(".video").boundingBox();
    const play = await page.locator(".video-poster .play").boundingBox();
    expect(Math.abs(play.width - play.height), `round at ${width}px`).toBeLessThan(1);
    expect(play.y - card.y, `inside the card at ${width}px`).toBeGreaterThan(10);
  }
});

test("a link to #press opens the press kit", async ({ page }) => {
  await page.goto("/#press");
  await expect(page.locator("#press")).toHaveAttribute("open", "");
});

test("copy buttons copy the visible bio text", async ({ page, context, browserName }) => {
  test.skip(browserName !== "chromium", "clipboard permissions are Chromium-only");
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.goto("/#press");
  await page.getByRole("button", { name: "Copy short bio" }).click();
  await expect(page.getByRole("button", { name: "Copied" })).toBeVisible();
  const copied = await page.evaluate(() => navigator.clipboard.readText());
  const visible = (await page.locator("#bio-short").textContent()).replace(/\s+/g, " ").trim();
  expect(copied).toBe(visible);
  await expect(page.locator("#copy-status")).toHaveText("Copied to clipboard");
});

test("security headers are sent", async ({ request }) => {
  const response = await request.get("/");
  const headers = response.headers();
  expect(headers["content-security-policy"]).toContain("default-src 'none'");
  expect(headers["content-security-policy"]).not.toContain("unsafe-inline");
  expect(headers["content-security-policy"]).toContain("style-src 'self';");
  expect(headers["strict-transport-security"]).toContain("max-age=");
  expect(headers["x-content-type-options"]).toBe("nosniff");
  expect(headers["cross-origin-opener-policy"]).toBe("same-origin");
  expect(headers["content-security-policy-report-only"]).toContain("require-trusted-types-for 'script'");
});

test("the stylesheet and the script are versioned and cached for a year", async ({ page, request }) => {
  await page.goto("/");
  const urls = await page.evaluate(() => [
    document.querySelector('link[rel="stylesheet"]').getAttribute("href"),
    document.querySelector('script[src^="/js/"]').getAttribute("src"),
  ]);
  for (const url of urls) {
    expect(url).toMatch(/\?v=[0-9a-f]{10}$/);
    const response = await request.get(url);
    expect(response.status()).toBe(200);
    expect(response.headers()["cache-control"]).toContain("immutable");
  }
});

test("Polish text does not pull in the extended-Latin font files", async ({ page }) => {
  const fonts = [];
  page.on("request", (request) => {
    if (request.resourceType() === "font") fonts.push(new URL(request.url()).pathname);
  });
  await page.goto("/");
  await page.evaluate(() => document.fonts.ready);
  await page.locator("#media details summary").click();
  await page.evaluate(() => document.fonts.ready);
  expect(fonts.filter((f) => f.includes("latin-ext"))).toEqual([]);
  expect(fonts).toContain("/fonts/instrument-sans-latin-pl.woff2");
});

test("sections without their own menu item highlight the one they belong to", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  await page.evaluate(() => document.getElementById("references").scrollIntoView({ block: "start" }));
  await expect(page.locator('.nav a[href="#background"]')).toHaveAttribute("aria-current", "location");
});

test("privacy page: indexable no, errors no, accessibility violations no", async ({ page }) => {
  const problems = await watch(page);
  const response = await page.goto("/privacy");
  expect(response.status()).toBe(200);
  await expect(page.locator('meta[name="robots"]')).toHaveAttribute("content", /noindex/);
  const axe = await new AxeBuilder({ page }).withTags(AXE_TAGS).analyze();
  expect(axe.violations.map((v) => v.id)).toEqual([]);
  expect(problems).toEqual([]);
});

test("privacy and 404 use the shared stylesheet with their own type", async ({ page }) => {
  await page.goto("/privacy");
  const privacy = await page.evaluate(() => ({
    h1: getComputedStyle(document.querySelector("h1")).fontFamily,
    h2: getComputedStyle(document.querySelector("h2")).fontFamily,
  }));
  expect(privacy.h1).toContain("Instrument Serif");
  expect(privacy.h2).toContain("Instrument Sans");
  await page.goto("/no-such-page");
  const bg = await page.evaluate(() => getComputedStyle(document.body).backgroundColor);
  expect(bg).toBe("rgb(11, 19, 36)");
});

test("unknown pages return the 404 page with status 404", async ({ page }) => {
  const problems = await watch(page);
  const response = await page.goto("/no-such-page");
  expect(response.status()).toBe(404);
  await expect(page.locator("h1")).toHaveText("This page doesn't exist");
  await expect(page.locator('meta[name="robots"]')).toHaveAttribute("content", /noindex/);
  const axe = await new AxeBuilder({ page }).withTags(AXE_TAGS).analyze();
  expect(axe.violations.map((v) => v.id)).toEqual([]);
  expect(problems.filter((p) => !p.includes("404"))).toEqual([]);
});

