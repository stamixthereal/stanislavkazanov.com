// The production site in a real browser, with the real analytics beacon and
// whatever Cloudflare adds on the way. Catches what curl cannot: CSP violations,
// scripts injected by Cloudflare features, cookies and a stylesheet that did not apply.
import { test, expect } from "@playwright/test";

// Console errors and enforced CSP violations fail the test. Violations of the report-only
// policy (Trusted Types) are listed in the report as annotations: they show whether the
// policy can be moved into the enforced CSP (see README).
async function watch(page) {
  const problems = [];
  const reportOnly = [];
  page.on("console", (message) => {
    if (message.type() !== "error") return;
    const text = message.text();
    if (/report[- ]only/i.test(text) || text.startsWith("CSP violation (report)")) reportOnly.push(text);
    else problems.push(text);
  });
  page.on("pageerror", (error) => problems.push(`exception: ${error.message}`));
  await page.addInitScript(() => {
    document.addEventListener("securitypolicyviolation", (e) => {
      console.error(`CSP violation (${e.disposition}): ${e.violatedDirective} ${e.blockedURI} ${e.sourceFile || ""}`);
    });
  });
  return { problems, reportOnly };
}

function annotate(reportOnly) {
  for (const text of new Set(reportOnly)) test.info().annotations.push({ type: "report-only CSP", description: text });
}

for (const path of ["/", "/privacy"]) {
  test(`${path}: no CSP violations, errors, cookies or unexpected scripts`, async ({ page, context, baseURL }) => {
    const { problems, reportOnly } = await watch(page);

    const response = await page.goto(path, { waitUntil: "load" });
    expect(response.status()).toBe(200);
    await page.waitForTimeout(3000); // let the beacon send its data

    // Only the site's own script and the Cloudflare Web Analytics beacon.
    const origin = new URL(baseURL).origin;
    const scripts = await page.evaluate(() =>
      Array.from(document.scripts).map((s) => s.src || `inline ${s.type || "script"}`)
    );
    const unexpected = scripts.filter(
      (src) =>
        src !== "inline application/ld+json" &&
        !src.startsWith(`${origin}/js/`) &&
        src !== "https://static.cloudflareinsights.com/beacon.min.js"
    );
    expect(unexpected, "scripts that are not part of the site").toEqual([]);

    // The stylesheet applied (a CSP or path mistake would leave the page unstyled).
    const font = await page.evaluate(() => getComputedStyle(document.querySelector("h1")).fontFamily);
    expect(font).toContain("Instrument Serif");

    expect(await context.cookies(), "the privacy page says there are no cookies").toEqual([]);
    annotate(reportOnly);
    expect(problems).toEqual([]);
  });
}

test("the YouTube player loads inside its sandbox", async ({ page }) => {
  const { problems, reportOnly } = await watch(page);
  await page.goto("/", { waitUntil: "load" });
  await page.locator(".video-poster").click();
  const frame = page.locator(".video iframe");
  await expect(frame).toHaveAttribute("sandbox", /allow-scripts/);
  // The player itself. YouTube sometimes answers data-centre addresses with a consent or
  // bot check instead, so a missing player is noted in the report rather than failing.
  const player = page.frameLocator(".video iframe").locator(".html5-video-player");
  try {
    await expect(player).toBeAttached({ timeout: 15000 });
  } catch {
    test.info().annotations.push({ type: "warning", description: "the YouTube player did not appear within 15 s; check the video by hand" });
  }
  annotate(reportOnly);
  expect(problems.filter((p) => p.startsWith("CSP violation"))).toEqual([]);
});
