# stanislavkazanov.com

Personal website of Stanislav Kazanov. Static HTML, no build step, deployed by Cloudflare Pages after the checks in GitHub Actions pass.

**To change the site: edit a file in `public/` and commit to `main`.** GitHub sets versions and dates, runs the checks and publishes the result a few minutes later. If a check fails, nothing is published, the old version stays online and GitHub sends an email.

## Layout

```
public/                 the site; only this folder is published
  index.html            home page
  privacy.html, 404.html
  css/site.css          the one stylesheet for all pages
  js/site.js            small enhancements; the page works without it
  _headers              security headers, CSP, caching, Early Hints
  robots.txt, sitemap.xml, llms.txt, .well-known/security.txt
  img/, press/, fonts/
scripts/
  release.py            sets ?v= versions, moves dates after a change, then runs check_site.py (GitHub runs it)
  release-fingerprint.txt  written by release.py: what the dates describe, and the fonts
  check_site.py         links, anchors, images, versions, metadata, JSON-LD, llms.txt, dates, headers
  serve.mjs             local server with Pages behaviour, real headers and compression
  publish.sh            commits versions and dates, puts public/ on the production branch (deploy job only)
  wait_for_deploy.sh    waits until the live site serves the files of this checkout
  check_live.sh         headers, caching, redirects, certificate, DNS and mail records of the live site
tests/                  Playwright + axe against the local server
  site.spec.js          behaviour, accessibility, headers, both themes
  layout.spec.js        layout rules on 11 screen sizes and with text twice as large
tests/live/             Playwright against the live site
.github/workflows/      checks.yml (checks and deploy), live.yml (live site), keepalive.yml
.github/requirements-ci.txt  Python tools for CI, pinned with hashes
lighthouserc.json       Lighthouse budgets
lychee.toml             external link check (monthly)
```

Two branches:

- `main`: this repository, the only branch to edit.
- `production`: only the contents of `public/`, one commit per publication, written by the deploy job. Never edit it by hand.

Cloudflare Pages settings: **production branch `production`**, automatic deployments of other branches off, build command, output directory and root directory empty. Because `production` holds nothing but the site, Cloudflare installs no packages and cannot publish a file from outside `public/`.

## Working on the site locally (optional)

```
npm ci                       # once: test tools (install scripts are off, see .npmrc)
npm run serve                # http://localhost:4173 with production headers
npm run release              # what GitHub does on every push: versions, dates, site checks
npm run check                # site checks and HTML validation
npm test                     # browser tests (CHROME_PATH=/path/to/chrome to use your Chrome)
npm run lighthouse           # Lighthouse budgets for / and /privacy
npm run live                 # headers, caching, redirects, DNS and mail records of the production site
npm run test:live            # the production site in a browser
```

Node: 24 in CI (`.nvmrc`); locally 22.22 or newer also works.

## Rules that keep the checks green

- **Versions and dates are automatic.** On every push to `main` GitHub runs `release.py` and commits the result as "Update versions and dates". It sets `?v=` on the stylesheet, the script and the images, moves `lastmod`, `dateModified` and the "Last updated" line of `llms.txt` only when the content really changed (CSS, JS and fonts do not count), and moves the privacy date only when the privacy page changed. A run every Monday moves the footer year and the `security.txt` expiry when it is time. With a local clone, run `git pull` before the next change.
- **No inline code.** Styles live in `css/site.css`, scripts in `js/`. The CSP allows `'self'` only: no `<style>`, `style="..."`, inline `<script>` or `onclick=...` (JSON-LD is fine). `check_site.py` fails on any of them.
- **Trusted Types** run in report-only mode (`Content-Security-Policy-Report-Only` in `_headers`). The local tests fail on any report-only violation; the live test lists them as annotations. When the live runs show none for a few weeks, move `require-trusted-types-for 'script'; trusted-types 'none'` into the enforced CSP.
- **Images.** Every `<img>` needs `alt`, `width` and `height`. Every file in `src`, `srcset` and the `<source>` elements (JPEG, PNG, AVIF) must have that shape, and a `480w` descriptor must match the real width.
- **Caching.** CSS, JS and images are cached for a year and loaded with `?v=<hash>`, so they can change in place. Fonts are cached for a year without a version: when one changes, give the file a new name (`release.py` refuses one that changed under the same name). Files with a fixed public address (`og.jpg`, `/press/`, icons) are cached for a week and may change in place.
- **Fonts.** The base Instrument Sans file also carries the Polish letters, so Polish text does not load the latin-ext file. If you add text in another script, check the `unicode-range` of the faces in `site.css`.
- **Facts in three places.** The page, the JSON-LD and `llms.txt`. `check_site.py` checks that the JSON-LD lists exactly the articles of the Writing section (each with `datePublished` in the month the page shows) and exactly the titled press items of the Media section (as `NewsArticle` nodes), and that `llms.txt` has the job title, email and profiles, lists every article and press item and links only to pages the home page links to. Wording is up to you.
- **Layout.** `site.css` is phone first with two breakpoints: 40em (tablets, phones on their side) and 60em (laptops). Colours, spacing and the 44px tap size are tokens at the top of the file; the dark blocks set `--accent` once for everything inside. `layout.spec.js` checks every size from 320 to 1920px: nothing cut off or overlapping, the name, photo and first button on the first screen, tap targets of 44px, a sticky bar that takes no more than a sixth of the screen.
- **Icons** are `<symbol>`s at the top of `index.html`; use them with `<svg aria-hidden="true"><use href="#i-..."/></svg>`.
- **Navigation.** The menu highlights the section in view. A section without its own menu item names the item it belongs to with `data-nav="..."`.
- **A new external link keeps failing the monthly check** while it works in a browser: add the site to `exclude` in `lychee.toml`.

## CI and deployment

`.github/workflows/checks.yml`, on every push to `main` and every pull request:

1. **static checks**: site checks, HTML validation, registry signatures of the npm packages, shellcheck, and the workflows themselves with actionlint and zizmor.
2. **browser tests**: Playwright and axe on desktop and phone, light and dark mode.
3. On `main`, when both passed, **deploy**: commits the versions and dates to `main`, puts the contents of `public/` on `production` (one atomic push, never with force; nothing moves when the site is unchanged), waits until the live site serves exactly those files (`wait_for_deploy.sh`), then runs **live site** (`live.yml`) against it.

Mondays run the same steps without a push. Pull requests add Lighthouse budgets for `/` and `/privacy` (accessibility, best practices and SEO = 100 on `/`, CLS < 0.05, page < 300 KB fail the job; performance, LCP and TBT only warn because CI runners vary). The first day of the month checks the external links.

Only the deploy job can write to the repository. It runs no npm package and no third-party action, and the repository holds no secrets or API keys.

`.github/workflows/live.yml`: daily, after every deployment and on demand. `check_live.sh` compares the live headers with `public/_headers`, checks HSTS, caching, Early Hints, redirects, the pages.dev copy, AI crawlers, Cloudflare features that rewrite HTML, the certificate, DNSSEC, CAA, the Email Routing MX records, SPF, DMARC and the HSTS preload list. Then the live pages are loaded in Chrome, which fails on CSP violations, console errors, cookies or unexpected scripts, and the video player is opened.

`.github/workflows/keepalive.yml`: weekly, re-enables the scheduled workflows, because GitHub turns off schedules in public repositories after 60 days without commits.

Actions are pinned to commit SHAs, Python tools to hashes, actionlint to a release checksum (update `ACTIONLINT_VERSION` and `ACTIONLINT_SHA256` in `checks.yml` by hand). Dependabot proposes updates four times a year, each release only after 7 days.

## When something goes wrong

- **A check failed.** The site is still the previous version. Open the failed run in the Actions tab: the message names the file and the problem. Fix it and commit again.
- **Checks passed, but the site did not change.** Cloudflare Pages > Deployments shows whether the build of `production` ran; "Retry deployment" starts it again.
- **The new version is live and wrong.** Cloudflare Pages > Deployments > an older deployment > "Rollback to this deployment" brings the old version back at once. Then revert the commit on `main`.
- **An email about "live site".** The daily check found a difference between the site and what it should be; the log line marked `FAIL` says which setting or record.
