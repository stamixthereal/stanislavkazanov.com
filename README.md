# stanislavkazanov.com

Personal website of Stanislav Kazanov. Static files, built by one Python script, served by Cloudflare Pages after the checks in GitHub Actions pass.

## Changing the site

| What | Where |
|---|---|
| Articles, press mentions, job title, email | `content/site.toml`, one place for the page, the structured data and `llms.txt` |
| Everything else on the page | `public/index.html`, `public/privacy.html` |
| Look | `public/css/site.css` |
| Photos | replace the file in `public/img/` under the same name |

1. Edit the file on GitHub, press **Commit changes** and choose **Create a new branch**. `main` takes changes only through a pull request.
2. In the pull request press **Enable auto-merge**. GitHub merges it when the checks pass, and a few minutes later the change is live.

If a check fails, nothing is published, the old version stays online and GitHub sends an email. Dates, versions and the year in the footer are set automatically.

## How it works

```
public/                 the source of the site: pages with {{placeholders}}, styles, script, images
content/site.toml       articles, press, job title, email
content/structured-data.json  the rest of the JSON-LD
scripts/
  build.py              public/ + content/ -> dist/ (not committed)
  check_site.py         links, images, metadata, headers and security.txt of dist/
  serve.mjs             local server with Pages behaviour, real headers and compression
  site_tree.sh          one fingerprint for a whole folder
  publish.sh            puts dist/ on the production branch (deploy job only)
  wait_for_deploy.sh    waits until the live site serves the published files
  check_live.sh         headers, caching, redirects, certificate, DNS and mail records of the live site
tests/scripts/          tests of build.py, check_site.py and publish.sh
tests/site.spec.js      behaviour, accessibility and headers in Chrome, Safari (WebKit) and Firefox
tests/layout.spec.js    layout rules on 11 screen sizes and with text twice as large
tests/live/             the live site in a browser
.github/workflows/      checks.yml (build, checks, deploy), live.yml (live site), keepalive.yml
```

Two branches:

- `main`: the source, the only branch to edit.
- `production`: only the built site, one commit per publication. Nobody can push to it by hand.

**Build.** `build.py` fills the placeholders and puts a hash of the content into the names of stylesheets, scripts, images and fonts: `/css/site.css` is published as `/css/site.0123456789.css`. A changed file gets a new address, so everything can be cached for a year. An address that does not exist yet answers 404 and is not cached. `lastmod`, `dateModified` and "Last updated" move only when the content differs from the published site; styles, scripts and fonts do not count.

**Checks** (`checks.yml`, every pull request and every push to `main`):

1. **build**: tests of the scripts, the build, `check_site.py`. The result is kept with its fingerprint, and all later jobs use this one build.
2. **static checks**: HTML validation, registry signatures of the npm packages, shellcheck, ruff, actionlint and zizmor.
3. **browser tests**: Playwright and axe in Chrome, Safari (WebKit) and Firefox, light and dark mode.
4. Pull requests add **Lighthouse budgets** for `/` and `/privacy`: accessibility, best practices and SEO = 100 on `/`, CLS < 0.05, page < 300 KB. Performance only warns, because CI runners vary.

**Deploy**, on `main` only: publishes the build if it still has the fingerprint of the tested one, waits until the live site serves it, then runs **live site**. Mondays run the same steps, so the footer year and the `security.txt` expiry move on their own. The first day of the month checks the external links.

**Live site** (`live.yml`): daily and after every deployment. Compares the site with the `production` branch and checks HSTS, caching, Early Hints, redirects, AI crawlers, Cloudflare features that rewrite HTML, the certificate, DNSSEC, CAA, MX, SPF, DMARC, MTA-STS and TLS-RPT. Then Chrome loads the pages and fails on CSP violations, console errors, cookies or unexpected scripts.

**Keepalive** (`keepalive.yml`): weekly, because GitHub turns off schedules in public repositories after 60 days without commits.

## Settings outside this repository

GitHub:

- Ruleset for `main`: pull request, the checks `build`, `static checks`, `browser tests` and `lighthouse budgets`, and CodeQL without alerts of high severity required, no deletion, no force push.
- Ruleset for `production`: the check `publish approved` from GitHub Actions required, no deletion, no force push. Only `publish.sh` gives that check, so a push by hand is refused, and the repository needs no secrets.
- Actions: only actions by GitHub and `lycheeverse/lychee-action`, pinned to a commit. Workflows of all outside contributors need approval. The environment `production` accepts only `main`.
- CodeQL, secret scanning with push protection, Dependabot and private vulnerability reporting are on.
- Auto-merge and automatic deletion of merged branches are on.

Cloudflare:

- Pages: production branch `production`, automatic deployments of other branches off, build command and output directory empty. Custom domains: the site, `www` and `mta-sts`.
- The Pages project is still connected under the old name of this repository, `stamixthereal.github.io`, and GitHub redirects it. Do not create a new repository with that name.
- SSL/TLS: Full (strict), minimum TLS 1.2 (with 1.3 the link previews of LinkedIn and X break), HSTS for 12 months with subdomains and without preload. The same value is in `public/_headers`.
- MTA-STS is in testing mode: senders report problems to hello@ and still deliver. After a few weeks of reports without failures set `mode: enforce` and `max_age: 604800` in `public/.well-known/mta-sts.txt`, publish, then put a new `id` into the TXT record `_mta-sts`.
- Network Error Logging: off, the privacy page does not mention it. Pages sends its headers all the same, so a response header rule removes `nel` and `report-to`.
- Redirects: `*.pages.dev` (bulk redirect), `www` and everything on `mta-sts` except the policy file (redirect rules) go to the site. Bot Fight Mode, Rocket Loader and email obfuscation stay off: they inject scripts that the CSP blocks.

## Working locally (optional)

Needs Python 3.11+ and Node 24 (22.22 or newer also works).

```
npm ci                       # once: test tools (install scripts are off, see .npmrc)
npm run serve                # build, then http://localhost:4173 with production headers
npm run check                # build, site checks and HTML validation
npm run test:scripts         # tests of the Python and shell scripts
npm test                     # browser tests; with your own Chrome only:
                             # CHROME_PATH=/path/to/chrome npm test -- --project=desktop --project=phone --project=layout
npm run lighthouse           # Lighthouse budgets
npm run live                 # the live site against dist/ (build first)
npm run test:live            # the live site in a browser
```

## Rules that keep the checks green

- **No inline code.** Styles live in `site.css`, scripts in `site.js`. The CSP allows files of the site only, and Trusted Types block `innerHTML` and similar. JSON-LD is fine.
- **Images.** Every `<img>` needs `alt`, `width` and `height`, and every file it can load has that shape.
- **Layout.** Phone first, two breakpoints: 40em and 60em. `layout.spec.js` measures every size from 320 to 1920px: nothing cut off or overlapping, tap targets of 44px, a bar that takes no more than a sixth of the screen.
- **Folded blocks.** `<details class="fold">` is a button on phones and always open on larger screens.
- **Icons** are `<symbol>`s at the top of `index.html`. Links to other sites use `#i-ext`.
- **Navigation.** The menu highlights the section in view. A section without its own item names one with `data-nav="..."`.
- **A new external link keeps failing the monthly check** while it works in a browser: add the site to `exclude` in `lychee.toml`.

## When something goes wrong

- **A check failed.** The site is still the previous version. The failed run in the Actions tab names the file and the problem.
- **Checks passed, but the site did not change.** Cloudflare Pages > Deployments shows whether the build of `production` ran; "Retry deployment" starts it again.
- **The new version is live and wrong.** Cloudflare Pages > Deployments > an older deployment > "Rollback to this deployment" brings it back at once. Then revert the pull request.
- **Something was published that must not be public.** Deleting the file is not enough: Cloudflare Pages keeps serving its old copy for up to a week, and "Purge Everything" does not remove that copy (tried in December 2026). Change every password or key it contained first, the Git history keeps the file too. Then block the address in Cloudflare (Security > Security rules, URI Path equals the address), which works at once, and remove the rule after a week.
- **An email about "live site".** The line marked `FAIL` in the log says which setting or record differs.

## License

See [LICENSE](LICENSE): scripts and tests are MIT, texts, photos and design are not free to reuse.
