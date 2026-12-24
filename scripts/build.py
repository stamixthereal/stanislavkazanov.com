#!/usr/bin/env python3
"""Build the site: public/ and content/ go in, dist/ comes out. Standard library only (Python 3.11+).

  python3 scripts/build.py                     # a local build, dated now
  python3 scripts/build.py --previous <folder> # keep the dates of the published site when
                                               # its content is the same (GitHub does this)

What it does:
  * fills the {{...}} placeholders in the pages, llms.txt, sitemap.xml and security.txt.
    Articles, press mentions, job title and email come from content/site.toml, the rest of
    the structured data from content/structured-data.json;
  * puts a hash of the content into the names of stylesheets, scripts, images and fonts
    (/css/site.css becomes /css/site.0123456789.css) and updates every reference. A file
    that changes gets a new address, so browsers and Cloudflare can keep each one for a
    year, and an address that does not exist yet is a 404 that nobody caches;
  * sets the dates. lastmod, dateModified and "Last updated" move only when the content
    differs from the published site: search engines stop trusting dates that move without
    a change. Stylesheets, scripts and fonts are not content.

Nothing here is committed: main holds the source, the branch production holds dist/.
"""
import argparse
import datetime as dt
import hashlib
import html
import json
import pathlib
import re
import shutil
import sys
import tomllib
from zoneinfo import ZoneInfo

ROOT = pathlib.Path(__file__).resolve().parents[1]
TEMPLATES = {".html", ".txt", ".xml"}
HASHED = re.compile(r"/(?:css|js|img|fonts)/[\w.-]+\.(?:css|js|avif|jpe?g|png|svg|webp|woff2)")
PLACEHOLDER = re.compile(r"\{\{(\w+)\}\}")
INNOWISE = "https://innowise.com/#organization"
PERSON = "https://stanislavkazanov.com/#person"
ICON = '<svg width="18" height="18" aria-hidden="true"><use href="#i-ext"/></svg>'
TOP_ARTICLES = 3  # the rest fold behind a button on phones


class BuildError(Exception):
    """A mistake in the source. The message says what to fix."""


# --- content/site.toml ---------------------------------------------------------------


def load_content(folder):
    path = folder / "site.toml"
    try:
        content = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as error:
        raise BuildError(f"content/site.toml: {error}") from None
    required = {
        "articles": ("title", "url", "outlet", "kind", "date"),
        "press": ("title", "url", "outlet"),
        "also_quoted": ("url", "outlet"),
    }
    optional = {"press": {"more", "lang", "note"}}
    for key in ("job_title", "email"):
        if not content.get("person", {}).get(key):
            raise BuildError(f"content/site.toml: [person] has no {key}")
    seen = set()
    for kind, fields in required.items():
        for number, item in enumerate(content.get(kind, []), 1):
            where = f"content/site.toml: [[{kind}]] number {number} ({item.get('title') or item.get('outlet') or '?'})"
            for field in fields:
                if not item.get(field):
                    raise BuildError(f"{where} has no {field}")
            unknown = set(item) - set(fields) - optional.get(kind, set())
            if unknown:
                raise BuildError(f"{where} has an unknown field: {', '.join(sorted(unknown))}")
            if not item["url"].startswith("https://"):
                raise BuildError(f"{where}: the url must start with https://")
            if "date" in fields and type(item["date"]) is not dt.date:
                raise BuildError(f"{where}: write the date without quotes, like 2026-04-29")
            if item["url"] in seen:
                raise BuildError(f"{where}: this url is already in the file")
            seen.add(item["url"])
        if not content.get(kind):
            raise BuildError(f"content/site.toml: no [[{kind}]] entries")
    return content


def plain(text):
    """Typographic quotes become straight ones in JSON-LD and llms.txt."""
    return text.translate({0x2018: "'", 0x2019: "'", 0x201C: '"', 0x201D: '"'})


def link(item, inner):
    return f'<a href="{html.escape(item["url"])}">{inner}</a>'


def sentence(parts):
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


def article_html(item, featured):
    label = " · ".join((["Featured"] if featured else []) + [item["outlet"], item["kind"]])
    inner = (
        f'<span class="src">{html.escape(label)}</span>'
        f'<span class="t">{html.escape(item["title"], quote=False)}</span>'
        f'<span class="date">{item["date"]:%B %Y}{ICON}</span>'
    )
    return f'<li class="{"featured " if featured else ""}reveal">{link(item, inner)}</li>'


def press_html(item):
    title = html.escape(item["title"], quote=False)
    if item.get("lang"):
        title = f'<span lang="{html.escape(item["lang"])}">{title}</span>'
    if item.get("note"):
        title += f' ({html.escape(item["note"], quote=False)})'
    inner = f'<span class="outlet">{html.escape(item["outlet"])}</span><span class="title">{title}</span>{ICON}'
    return f"<li>{link(item, inner)}</li>"


def lines(items, indent):
    return "\n".join(" " * indent + item for item in items)


def structured_data(content, folder, values):
    text = fill((folder / "structured-data.json").read_text(encoding="utf-8"), values, "content/structured-data.json")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        raise BuildError(f"content/structured-data.json: {error}") from None
    for item in content["articles"]:
        innowise = item["outlet"] == "Innowise"
        data["@graph"].append(
            {
                "@type": "Article",
                "url": item["url"],
                "headline": plain(item["title"]),
                "datePublished": item["date"].isoformat(),
                "inLanguage": "en",
                "author": {"@id": PERSON},
                "publisher": {"@id": INNOWISE} if innowise else {"@type": "Organization", "name": item["outlet"]},
            }
        )
    for item in content["press"]:
        node = {"@type": "NewsArticle", "url": item["url"], "headline": plain(item["title"])}
        if item.get("lang"):
            node["inLanguage"] = item["lang"]
        node["publisher"] = {"@type": "Organization", "name": item["outlet"]}
        node["mentions"] = {"@id": PERSON}
        data["@graph"].append(node)
    # "<" is escaped so that no text can close the <script> element.
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")


# --- templates and files ----------------------------------------------------------------


def fill(text, values, name):
    def value(match):
        if match.group(1) not in values:
            raise BuildError(f"{name}: nothing to put in place of {match.group(0)}")
        return values[match.group(1)]

    return PLACEHOLDER.sub(value, text)


def placeholders(content, folder, dates):
    person = content["person"]
    articles = [article_html(item, number == 0) for number, item in enumerate(content["articles"])]
    values = {
        "job_title": html.escape(person["job_title"]),
        "email": html.escape(person["email"]),
        "press": lines([press_html(x) for x in content["press"] if not x.get("more")], 8),
        "press_more": lines([press_html(x) for x in content["press"] if x.get("more")], 10),
        "also_quoted": sentence([link(x, html.escape(x["outlet"])) for x in content["also_quoted"]]),
        "articles": lines(articles[:TOP_ARTICLES], 8),
        "articles_more": lines(articles[TOP_ARTICLES:], 10),
        # llms.txt
        "press_list": "\n".join(
            f"- [{plain(x['title'])}]({x['url']}) ({x['outlet']}{'; ' + x['note'] if x.get('note') else ''})"
            for x in content["press"]
        ),
        "also_quoted_list": sentence([f"[{x['outlet']}]({x['url']})" for x in content["also_quoted"]]),
        "articles_list": "\n".join(
            f"- [{plain(x['title'])}]({x['url']}) ({x['outlet']}, {x['date']:%B %Y})" for x in content["articles"]
        ),
        **dates,
    }
    raw = {**values, "job_title": person["job_title"], "email": person["email"]}
    values["structured_data"] = structured_data(content, folder, raw)
    return values


def digest(data):
    return hashlib.sha256(data).hexdigest()[:10]


def hashed_name(path, data):
    return path.with_name(f"{path.stem}.{digest(data)}{path.suffix}")


def write_site(source, content_folder, out, dates):
    """One complete build into the folder out, with the given dates."""
    content = load_content(content_folder)
    values = placeholders(content, content_folder, dates)
    shutil.rmtree(out, ignore_errors=True)
    files = sorted(p for p in source.rglob("*") if p.is_file() and p.name != ".DS_Store")
    names = {}  # "/css/site.css" -> "/css/site.0123456789.css"

    def rename(text, where):
        def new(match):
            if match.group(0) not in names:
                raise BuildError(f"{where} points to a missing file: {match.group(0)}")
            return names[match.group(0)]

        return HASHED.sub(new, text)

    def save(path, data):
        target = out / path.relative_to(source)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    def address(path):
        return "/" + path.relative_to(source).as_posix()

    # Stylesheets come after the fonts and images they load, everything else last.
    assets = [p for p in files if HASHED.fullmatch(address(p))]
    for path in sorted(assets, key=lambda p: p.suffix in (".css", ".js")):
        data = path.read_bytes()
        if path.suffix in (".css", ".js"):
            data = rename(data.decode("utf-8"), path.name).encode("utf-8")
        target = hashed_name(path, data)
        names[address(path)] = address(target)
        save(target, data)
    for path in files:
        if path in assets:
            continue
        data = path.read_bytes()
        if path.suffix in TEMPLATES and path.parent.name != "fonts":
            data = rename(fill(data.decode("utf-8"), values, path.name), path.name).encode("utf-8")
        elif path.name == "_headers":
            data = rename(data.decode("utf-8"), path.name).encode("utf-8")
        save(path, data)


# --- dates ----------------------------------------------------------------------------

STYLE_NAMES = re.compile(r"/(css|js|fonts)/([\w-]+)\.[0-9a-f]{10}\.")
MODIFIED = re.compile(r'"dateModified":"([^"]*)"')
PRIVACY_DATE = re.compile(r"Last updated: (\d{1,2} [A-Z][a-z]+ \d{4})")


def content_keys(folder):
    """Hashes of what visitors read, without dates and without styles, scripts and fonts."""

    def text(name):
        path = folder / name
        return path.read_text(encoding="utf-8") if path.is_file() else ""

    page = re.sub(r"©\s*\d{4}", "", MODIFIED.sub("", STYLE_NAMES.sub(r"/\1/\2.", text("index.html"))))
    llms = re.sub(r"^Last updated: .*$", "", text("llms.txt"), flags=re.M)
    privacy = PRIVACY_DATE.sub("", STYLE_NAMES.sub(r"/\1/\2.", text("privacy.html")))
    fixed = [p for p in [folder / "og.jpg", *sorted((folder / "press").glob("*"))] if p.is_file()]
    site = page + llms + "".join(p.name + digest(p.read_bytes()) for p in fixed)
    return {"site": digest(site.encode()), "privacy": digest(privacy.encode())}


def security_expires(now, previous):
    """About eleven months ahead; an existing date stays until six months are left."""
    if previous and (dt.date.fromisoformat(previous[:10]) - now.date()).days >= 183:
        return previous
    year, month = now.year + (now.month + 10) // 12, (now.month + 10) % 12 + 1
    return f"{dt.date(year, month, 1) - dt.timedelta(days=1)}T23:59:00.000Z"


def dates_for(now, previous=None):
    """Dates of the previous site, or of now where there is none."""
    old = {}
    if previous:
        found = MODIFIED.search((previous / "index.html").read_text(encoding="utf-8"))
        privacy = PRIVACY_DATE.search((previous / "privacy.html").read_text(encoding="utf-8"))
        expires = re.search(r"^Expires: (\S+)", (previous / ".well-known/security.txt").read_text(encoding="utf-8"), re.M)
        old = {"iso": found and found[1], "privacy": privacy and privacy[1], "expires": expires and expires[1]}
    iso = old.get("iso") or now.isoformat()
    return {
        "modified_iso": iso,
        "modified_date": iso[:10],
        "privacy_date": old.get("privacy") or f"{now.day} {now:%B %Y}",
        "security_expires": security_expires(now, old.get("expires")),
        "year": str(now.year),
    }


def build(source, content_folder, out, now, previous=None):
    """Build with the published dates first; where the content differs, build again with today's."""
    if not previous or not (previous / "index.html").is_file():
        write_site(source, content_folder, out, dates_for(now))
        return {"site", "privacy"}
    dates = dates_for(now, previous)
    write_site(source, content_folder, out, dates)
    was, now_is = content_keys(previous), content_keys(out)
    changed = {key for key in was if was[key] != now_is[key]}
    if changed:
        fresh = dates_for(now)
        if "site" in changed:
            dates |= {"modified_iso": fresh["modified_iso"], "modified_date": fresh["modified_date"]}
        if "privacy" in changed:
            dates["privacy_date"] = fresh["privacy_date"]
        write_site(source, content_folder, out, dates)
    return changed


def main():
    parser = argparse.ArgumentParser(description="Build the site into dist/.")
    parser.add_argument("--previous", type=pathlib.Path, help="folder with the published site, for its dates")
    parser.add_argument("--out", type=pathlib.Path, default=ROOT / "dist")
    args = parser.parse_args()
    now = dt.datetime.now(ZoneInfo("Europe/Warsaw")).replace(microsecond=0)
    try:
        changed = build(ROOT / "public", ROOT / "content", args.out, now, args.previous)
    except BuildError as error:
        sys.exit(f"error: {error}")
    count = sum(1 for p in args.out.rglob("*") if p.is_file())
    print(f"Built {count} files. New dates: {', '.join(sorted(changed)) or 'none, the content is the same'}.")


if __name__ == "__main__":
    main()
