// Layout rules for the home page on every kind of screen, from a 320px phone to a wide desktop.
// They measure the page instead of comparing pictures, so new text does not break them,
// but text that no longer fits does.
import { test, expect } from "@playwright/test";

const SCREENS = [
  { name: "small phone", width: 320, height: 568 },
  { name: "Android phone", width: 360, height: 640 },
  { name: "iPhone", width: 390, height: 664 },
  { name: "large phone", width: 430, height: 740 },
  { name: "phone on its side", width: 844, height: 340 },
  { name: "narrow tablet", width: 640, height: 900 },
  { name: "tablet", width: 768, height: 1024 },
  { name: "large tablet", width: 834, height: 1110 },
  { name: "small laptop", width: 1024, height: 768 },
  { name: "laptop", width: 1366, height: 650 },
  { name: "desktop", width: 1920, height: 1080 },
];
const IPHONE = SCREENS[2];
const LARGE_TEXT = { name: "phone with text twice as large", width: 390, height: 664, text: 32 };

test.use({ contextOptions: { reducedMotion: "reduce" } });

test.beforeEach(async ({ context }, testInfo) => {
  test.skip(testInfo.project.name !== "desktop", "this file sets its own screen sizes");
  await context.route(/^https?:\/\/(?!127\.0\.0\.1)/, (route) => route.abort());
});

async function open(page, screen) {
  await page.setViewportSize({ width: screen.width, height: screen.height });
  if (screen.text) {
    // The browser setting "font size", which rem and the breakpoints in em follow.
    const cdp = await page.context().newCDPSession(page);
    await cdp.send("Page.enable");
    await cdp.send("Page.setFontSizes", { fontSizes: { standard: screen.text, fixed: screen.text } });
  }
  await page.goto("/");
  await page.evaluate(() => document.fonts.ready);
}

for (const screen of [...SCREENS, LARGE_TEXT]) {
  test(`nothing is cut off or overlaps: ${screen.name} (${screen.width}px)`, async ({ page }) => {
    await open(page, screen);
    if (screen.text) {
      const size = await page.evaluate(() => getComputedStyle(document.documentElement).fontSize);
      expect(size, "the larger text is really on").toBe(`${screen.text}px`);
    }
    await page.evaluate(() => document.querySelectorAll("details").forEach((d) => (d.open = true)));
    const problems = await page.evaluate(() => {
      const out = [];
      const name = (el) =>
        `${el.tagName.toLowerCase()}.${el.getAttribute("class") || ""} "${el.textContent.trim().slice(0, 30)}"`;
      const shown = (el) => el.checkVisibility() && !el.closest(".sr-only, .skip, .sprite, .wide");
      const width = document.documentElement.clientWidth;
      if (document.documentElement.scrollWidth > width)
        out.push(`the page scrolls sideways: ${document.documentElement.scrollWidth}px`);
      const menu = document.querySelector(".topbar nav"); // with very large text the menu may scroll
      for (const el of document.querySelectorAll("body *")) {
        if (!shown(el) || el.closest("svg") || (menu.contains(el) && el !== menu)) continue;
        const box = el.getBoundingClientRect();
        if (box.width && (box.right > width + 1 || box.left < -1)) out.push(`outside the screen: ${name(el)}`);
        const clips = getComputedStyle(el).overflowX !== "visible";
        if (clips && el !== menu && el.scrollWidth > el.clientWidth + 1) out.push(`cut off inside: ${name(el)}`);
      }
      // Text, figures and pictures that sit side by side must not run into each other.
      const groups =
        ".hero-grid, .hero-text, .cta, .stats, .figures, .figures li, .press a, .talk-body, .video-poster, .split, .tags, footer .wrap, .topbar .wrap";
      for (const group of document.querySelectorAll(groups)) {
        const boxes = [...group.children]
          .filter((el) => shown(el) && !["PICTURE", "FIGCAPTION"].includes(el.tagName))
          .map((el) => [el, el.getBoundingClientRect()]);
        boxes.forEach(([a, r], i) =>
          boxes.slice(i + 1).forEach(([b, q]) => {
            const x = Math.min(r.right, q.right) - Math.max(r.left, q.left);
            const y = Math.min(r.bottom, q.bottom) - Math.max(r.top, q.top);
            if (x > 1 && y > 1) out.push(`overlap: ${name(a)} and ${name(b)}`);
          }),
        );
      }
      // The name is two words on two lines: a third line means a broken word.
      const heading = document.querySelector("h1");
      const lines = heading.getBoundingClientRect().height / parseFloat(getComputedStyle(heading).lineHeight);
      if (Math.round(lines) !== 2) out.push(`the name takes ${lines.toFixed(1)} lines`);
      const card = document.querySelector(".video").getBoundingClientRect();
      const play = document.querySelector(".play").getBoundingClientRect();
      if (Math.abs(play.width - play.height) > 1) out.push("the play button is not round");
      if (play.top < card.top + 8) out.push("the play button sticks out of the video card");
      return out;
    });
    expect(problems).toEqual([]);
  });
}

for (const screen of SCREENS) {
  test(`first screen, menu and tap targets: ${screen.name} (${screen.width}px)`, async ({ page }) => {
    await open(page, screen);
    const first = await page.evaluate(() => {
      const box = (selector) => document.querySelector(selector).getBoundingClientRect();
      return {
        name: box("h1").bottom,
        photo: box(".portrait img").top,
        button: box(".hero .cta .btn").bottom,
        view: window.innerHeight,
      };
    });
    expect(first.name, "the name is on the first screen").toBeLessThan(first.view);
    expect(first.photo, "the photo starts on the first screen").toBeLessThan(first.view * 0.6);
    // On the two lowest screens the text comes first and the buttons follow right after it.
    if (screen.height >= 600) {
      expect(first.button, "the first button is on the first screen").toBeLessThanOrEqual(first.view);
    }

    // The menu fits, so nothing is hidden behind its edge.
    const menu = await page.locator(".topbar nav").evaluate((el) => [el.scrollWidth, el.clientWidth]);
    expect(menu[0]).toBeLessThanOrEqual(menu[1]);

    // Everything outside running text is at least 44px high (Apple's guideline, above WCAG 2.2 AA).
    const small = await page.evaluate(() =>
      [...document.querySelectorAll("a, button, summary")]
        .filter((el) => el.checkVisibility() && !el.closest(".skip, .also, .note, .mail-line > a, .stats, .facts dd"))
        .map((el) => [el.textContent.trim().slice(0, 30), Math.round(el.getBoundingClientRect().height)])
        .filter(([, height]) => height < 44),
    );
    expect(small).toEqual([]);

    // What stays on screen while reading takes no more than a sixth of it.
    await page.evaluate(() => document.getElementById("media").scrollIntoView({ block: "start" }));
    await expect(page.locator('.nav a[href="#media"]')).toHaveAttribute("aria-current", "location");
    const stuck = await page.evaluate(() => ({
      bar: document.querySelector(".topbar").getBoundingClientRect().bottom,
      heading: document.querySelector("#media .eyebrow").getBoundingClientRect().top,
      view: window.innerHeight,
    }));
    expect(stuck.bar).toBeGreaterThan(40);
    expect(stuck.bar / stuck.view).toBeLessThan(1 / 6);
    expect(stuck.heading, "the bar does not cover the section it jumped to").toBeGreaterThan(stuck.bar);
  });
}

test("the top bar has one colour over dark and light sections", async ({ page }) => {
  await open(page, IPHONE);
  const colours = await page.evaluate(() => {
    const bar = getComputedStyle(document.querySelector(".topbar"));
    return [bar.backgroundColor, bar.opacity, getComputedStyle(document.querySelector(".hero")).backgroundColor];
  });
  expect(colours).toEqual(["rgb(11, 19, 36)", "1", "rgb(11, 19, 36)"]);
});

test("on phones the logo and the button come back for keyboard users", async ({ page }) => {
  await open(page, IPHONE);
  const button = page.locator(".topbar .btn");
  await page.evaluate(() => window.scrollTo(0, 2000));
  await expect.poll(async () => (await button.boundingBox()).y).toBeLessThan(0);
  await page.locator(".hero .cta .btn").first().focus();
  await page.evaluate(() => window.scrollTo(0, 2000));
  await page.keyboard.press("Shift+Tab");
  await expect(button).toBeFocused();
  await expect.poll(async () => (await button.boundingBox()).y).toBeGreaterThanOrEqual(0);
});

test("cards are fully visible once they are well on screen", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await open(page, IPHONE);
  // Seen from the top of the page, cards further down are not blank (full-page screenshots).
  const waiting = await page.locator(".reveal").evaluateAll((cards) => cards.map((el) => getComputedStyle(el).opacity));
  expect(new Set(waiting)).toEqual(new Set(["1"]));
  const states = await page.evaluate(async () => {
    const out = [];
    for (const el of document.querySelectorAll(".reveal")) {
      el.scrollIntoView({ block: "center", behavior: "instant" });
      await new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
      const style = getComputedStyle(el);
      if (style.opacity !== "1" || !/^(none|0px)/.test(style.translate))
        out.push(`${el.className}: ${style.opacity} ${style.translate}`);
    }
    return out;
  });
  expect(states).toEqual([]);
});
