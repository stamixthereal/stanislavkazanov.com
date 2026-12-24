// Smoke tests for stanislavkazanov.com, run in Chrome, Safari (WebKit) and Firefox on desktop
// and phone screens (see playwright.config.js) against scripts/serve.mjs, which sends the
// production headers.
// Layout rules for all screen sizes are in layout.spec.js.
import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

const AXE_TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"];

// Stay offline: the analytics beacon gets an empty script, anything else external is blocked.
// The route is on the context, so it also covers frames from other sites (the YouTube player
// runs in its own process, where a page-level route does not reach).
test.beforeEach(async ({ context }) => {
  await context.route(/^https?:\/\/(?!127\.0\.0\.1)/, (route) =>
    route.request().url().startsWith("https://static.cloudflareinsights.com/")
      ? route.fulfill({ status: 200, contentType: "text/javascript", body: "" })
      : route.abort(),
  );
});

// Collects console errors, uncaught exceptions and CSP violations. Warnings count in Chrome
// only: Safari and Firefox also warn about headers that other browsers understand.
async function watch(page) {
  const chrome = page.context().browser().browserType().name() === "chromium";
  const problems = [];
  page.on("console", (message) => {
    if (message.type() === "error" || (chrome && message.type() === "warning"))
      problems.push(`${message.type()}: ${message.text()}`);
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
  test(`home page in ${colorScheme} mode: no errors, no CSP violations, no accessibility violations`, async ({
    page,
  }) => {
    const problems = await watch(page);
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    const response = await page.goto("/");
    expect(response.status()).toBe(200);
    const axe = await new AxeBuilder({ page }).withTags(AXE_TAGS).analyze();
    expect(axe.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`)).toEqual([]);
    expect(problems).toEqual([]);
  });
}

test("the menu highlights the section in view", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  await page.locator("#media h2").scrollIntoViewIfNeeded();
  await page.evaluate(() => document.getElementById("media").scrollIntoView({ block: "start" }));
  await expect(page.locator('.nav a[href="#media"]')).toHaveAttribute("aria-current", "location");
});

test("the skip link is the first focus stop and becomes visible", async ({ page, isMobile, browserName }) => {
  test.skip(isMobile || browserName === "webkit", "phones have no Tab key, and Safari skips links by default");
  await page.goto("/");
  await page.keyboard.press("Tab");
  const skip = page.locator(".skip");
  await expect(skip).toBeFocused();
  expect((await skip.boundingBox()).y).toBeGreaterThanOrEqual(0);
});

test("the video loads from youtube-nocookie only after a click", async ({ page, browserName }) => {
  const problems = await watch(page);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  await expect(page.locator(".video iframe")).toHaveCount(0);
  await page.locator(".video-poster").click();
  const frame = page.locator(".video iframe");
  await expect(frame).toHaveAttribute("src", /^https:\/\/www\.youtube-nocookie\.com\/embed\/2pl-_NY-0y8\?/);
  await expect(frame).toHaveAttribute(
    "sandbox",
    "allow-scripts allow-same-origin allow-presentation allow-popups allow-popups-to-escape-sandbox",
  );
  if (browserName === "chromium") await expect(frame).toBeFocused();
  const box = await page.locator(".video").boundingBox();
  expect(box.width / box.height, "the player is 16:9 on every screen").toBeCloseTo(16 / 9, 1);
  expect(problems.filter((p) => p.includes("CSP violation"))).toEqual([]);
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
  expect(headers["content-security-policy"]).toContain("require-trusted-types-for 'script'; trusted-types 'none'");
  expect(headers["strict-transport-security"]).toContain("max-age=");
  expect(headers["x-content-type-options"]).toBe("nosniff");
  expect(headers["cross-origin-opener-policy"]).toBe("same-origin");
});

test("stylesheet, script and images carry a hash in the name and are cached for a year", async ({ page, request }) => {
  await page.goto("/");
  const urls = await page.evaluate(() => [
    document.querySelector('link[rel="stylesheet"]').getAttribute("href"),
    document.querySelector('script[src^="/js/"]').getAttribute("src"),
    document.querySelector(".portrait img").getAttribute("src"),
  ]);
  for (const url of urls) {
    expect(url).toMatch(/\.[0-9a-f]{10}\.\w+$/);
    const response = await request.get(url);
    expect(response.status()).toBe(200);
    expect(response.headers()["cache-control"]).toContain("immutable");
    // The address of a version that does not exist (yet) must never be cached.
    const other = await request.get(url.replace(/[0-9a-f]{10}/, "0000000000"));
    expect(other.status()).toBe(404);
    expect(other.headers()["cache-control"]).toBe("no-store");
  }
});

test("the browser enforces Trusted Types", async ({ page }) => {
  await page.goto("/");
  const result = await page.evaluate(() => {
    if (!window.trustedTypes) return "not supported";
    try {
      document.createElement("div").innerHTML = "<b>text</b>";
      return "allowed";
    } catch {
      return "blocked";
    }
  });
  expect(["blocked", "not supported"]).toContain(result);
});

test("phones fold long blocks and keep Contact in the bar, larger screens show everything", async ({
  page,
  isMobile,
  browserName,
}) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  const story = page.locator(".case .fold p").first();
  const button = page.locator(".case summary").first();
  const articles = page.locator("#writing li");
  if (isMobile) {
    await expect(story).toBeHidden();
    await button.click();
    await expect(story).toBeVisible();
    await expect(button).toHaveText("Hide the story", { useInnerText: true });
    await expect(articles.nth(3)).toBeHidden();
    await page.evaluate(() => document.getElementById("media").scrollIntoView({ block: "start" }));
    await expect(page.locator(".nav-contact a")).toBeInViewport();
    await page.locator(".nav-contact a").click();
    await expect(page.locator("#contact h2")).toBeInViewport();
  } else {
    const supported = await page.evaluate(() => CSS.supports("selector(::details-content)"));
    test.skip(!supported, `this ${browserName} keeps the button on every screen`);
    await expect(button).toBeHidden();
    await expect(story).toBeVisible();
    await expect(articles.last()).toBeVisible();
    await expect(page.locator(".nav-contact")).toBeHidden();
  }
});

test("folded blocks have their own names for screen readers", async ({ page, isMobile }) => {
  await page.goto("/");
  for (const name of [
    "From stalled security reviews to a clean audit",
    "One ICT register instead of three spreadsheets",
    "More articles",
    "Two more recommendations",
  ])
    await expect(page.getByRole("group", { name, exact: true })).toHaveCount(1);
  if (isMobile) {
    const buttons = page.locator(".case summary");
    await expect(buttons.nth(0)).toHaveAccessibleName("Read the story From stalled security reviews to a clean audit");
    await expect(buttons.nth(1)).toHaveAccessibleName("Read the story One ICT register instead of three spreadsheets");
  }
});

test("links to other sites carry the same icon", async ({ page }) => {
  await page.goto("/");
  const icons = await page
    .locator(".press a, .writing a, a.more")
    .evaluateAll((links) => links.map((a) => a.querySelector("use")?.getAttribute("href")));
  expect(new Set(icons)).toEqual(new Set(["#i-ext"]));
});

test("Polish text does not pull in the extended-Latin font files", async ({ page, browserName }) => {
  test.skip(browserName !== "chromium", "the font files are the same in every browser");
  const fonts = [];
  page.on("request", (request) => {
    if (request.resourceType() === "font") fonts.push(new URL(request.url()).pathname);
  });
  await page.goto("/");
  await page.evaluate(() => document.fonts.ready);
  await page.locator("#media details summary").click();
  await page.evaluate(() => document.fonts.ready);
  expect(fonts.filter((f) => f.includes("latin-ext"))).toEqual([]);
  expect(fonts.some((f) => f.startsWith("/fonts/instrument-sans-latin-pl."))).toBe(true);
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
  await expect(page.locator("h1")).toHaveText("This page doesn’t exist");
  await expect(page.locator('meta[name="robots"]')).toHaveAttribute("content", /noindex/);
  const axe = await new AxeBuilder({ page }).withTags(AXE_TAGS).analyze();
  expect(axe.violations.map((v) => v.id)).toEqual([]);
  expect(problems.filter((p) => !p.includes("404"))).toEqual([]);
});
