#!/usr/bin/env python3
"""Update the dates and versions that otherwise go stale, then run the site checks.

GitHub Actions runs this on every push to main and commits the result (checks.yml and
publish.sh), so nobody has to. Locally it is optional:

  python3 scripts/release.py            # the same, before a local test
  python3 scripts/release.py --force    # move the dates even if nothing changed

What it changes:
  * ?v= on every reference to /css/site.css, /js/site.js and the images in /img/: the
    start of the file's SHA-256. The files are cached for a year, so a new version
    needs a new URL.
  * public/sitemap.xml <lastmod>, the JSON-LD dateModified in index.html and the
    "Last updated" line of llms.txt, only when the published content changed since
    the last run. Search engines stop trusting lastmod values that move without a
    real change, so CSS, JS and fonts do not count as content.
  * public/privacy.html "Last updated", only when the privacy page changed.
  * the footer year in index.html -> this year (always).
  * public/.well-known/security.txt Expires -> about 11 months ahead, when
    fewer than six months are left (always).
  * scripts/release-fingerprint.txt: hashes of the content the dates describe, and
    of every file under /fonts/. A font that changed under the same name is refused,
    because visitors would keep the old one for a year.
Then it runs scripts/check_site.py. Dates are Warsaw dates, as in check_site.py.
"""
import datetime as dt
import pathlib
import re
import subprocess
import sys

sys.dont_write_bytecode = True  # keep scripts/ free of __pycache__
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from check_site import (  # noqa: E402
    FINGERPRINT,
    IMAGE_REF,
    ROOT,
    VERSIONED,
    asset_version,
    changed_immutables,
    fingerprints,
    immutable_hashes,
    now,
    recorded_fingerprints,
)


def rewrite(path, pattern, replacement, count=1):
    text = path.read_text(encoding="utf-8")
    new, n = re.subn(pattern, replacement, text, count=count, flags=re.M)
    if n == 0 or (count and n != count):
        sys.exit(f"{path.name}: pattern not found: {pattern}")
    if new != text:
        path.write_text(new, encoding="utf-8")
        print(f"updated {path.relative_to(ROOT.parent)}", flush=True)


def main():
    current = now()
    today = current.date()
    force = "--force" in sys.argv
    old, old_immutable = recorded_fingerprints()

    changed = changed_immutables(old_immutable)
    if changed:
        sys.exit(
            "These files changed under the same name, but browsers cache them for a year:\n  "
            + "\n  ".join(changed)
            + "\nGive each new file a new name (for example instrument-sans-v2.woff2) and update the references."
        )

    # Versions of the stylesheet and the script in every page.
    for page in sorted(ROOT.glob("*.html")):
        text = page.read_text(encoding="utf-8")
        for path in VERSIONED:
            if path in text:
                rewrite(page, re.escape(path) + r"(\?v=[0-9a-f]*)?(?=[\"'])", f"{path}?v={asset_version(path)}", count=0)

        text = page.read_text(encoding="utf-8")
        stamped = IMAGE_REF.sub(
            lambda m: f"{m.group(1)}?v={asset_version(m.group(1))}" if (ROOT / m.group(1).lstrip("/")).is_file() else m.group(0),
            text,
        )
        if stamped != text:
            page.write_text(stamped, encoding="utf-8")
            print(f"updated image versions in {page.name}", flush=True)

    new = fingerprints()
    if force or old.get("site") != new["site"]:
        rewrite(ROOT / "sitemap.xml", r"<lastmod>[^<]*</lastmod>", f"<lastmod>{today.isoformat()}</lastmod>")
        rewrite(ROOT / "index.html", r'"dateModified":"[^"]*"', f'"dateModified":"{current.isoformat()}"')
        rewrite(ROOT / "llms.txt", r"^Last updated: \d{4}-\d{2}-\d{2}$", f"Last updated: {today.isoformat()}")
    else:
        print("content unchanged: lastmod, dateModified and llms.txt keep their dates", flush=True)

    if force or old.get("privacy") != new["privacy"]:
        stamp = f"{today.day} {today.strftime('%B')} {today.year}"
        rewrite(ROOT / "privacy.html", r"Last updated: \d{1,2} [A-Z][a-z]+ \d{4}", f"Last updated: {stamp}")

    rewrite(ROOT / "index.html", r"©\s*\d{4}", f"© {today.year}")

    sec = ROOT / ".well-known" / "security.txt"
    m = re.search(r"^Expires:\s*(\S+)", sec.read_text(encoding="utf-8"), re.M)
    expires = dt.date.fromisoformat(m.group(1)[:10]) if m else today
    if (expires - today).days < 183:
        year, month = today.year + (today.month + 10) // 12, (today.month + 10) % 12 + 1
        new_date = dt.date(year, month, 1) - dt.timedelta(days=1)
        rewrite(sec, r"^Expires:.*$", f"Expires: {new_date.isoformat()}T23:59:00.000Z")

    lines = [f"{key} {value}" for key, value in sorted(fingerprints().items())]
    lines += [f"immutable {name} {digest}" for name, digest in immutable_hashes().items()]
    FINGERPRINT.write_text(
        "# Written by scripts/release.py; checked by scripts/check_site.py. Do not edit.\n" + "\n".join(lines) + "\n",
        encoding="utf-8",
    )

    if subprocess.run([sys.executable, str(ROOT.parent / "scripts" / "check_site.py")]).returncode:
        sys.exit(1)


if __name__ == "__main__":
    main()
