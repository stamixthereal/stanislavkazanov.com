#!/usr/bin/env python3
"""Consistency checks for the static site in public/. Standard library only.

  python3 scripts/check_site.py                    # exit 1 if any check fails
  python3 scripts/check_site.py --today 2027-01-02  # pretend it is another day

Checks:
  * every local link, image, stylesheet, script, preload, og:image and Link header
    in _headers points to a file that exists;
  * every in-page anchor (#id) exists on that page;
  * no <style> blocks, style="" or on*="" attributes and no inline scripts
    (the CSP allows styles and scripts from files on the site only);
  * every page uses /css/site.css, and every reference to /css/site.css and
    /js/site.js carries ?v= with the current hash of the file (release.py sets it);
  * every <img> has alt, width and height; every file in its src and srcset and in
    the <source> elements of its <picture> (JPEG, PNG or AVIF) has that shape, and
    a "480w" descriptor matches the real width of the file;
  * og:image matches og:image:width and og:image:height;
  * JSON-LD parses and has the Person, ProfilePage and WebSite nodes; it lists exactly
    the articles of #writing, each with a datePublished in the month the page shows,
    and exactly the press links of #media as NewsArticle nodes that mention the person;
    the images it names exist; its dateModified matches <lastmod>;
  * llms.txt repeats the job title, email and profile links, lists every article and
    press link, links only to pages that the home page links to as well, and its
    "Last updated" date matches <lastmod>;
  * sitemap.xml: lastmod is a date and not in the future, every image:loc exists;
  * the year in the footer is the current year (only a warning in the first 14 days of January);
  * security.txt does not expire in the next 30 days and uses the same email;
  * title and description lengths, canonical and robots meta tags;
  * the CSPs (enforced and report-only) have no 'unsafe-inline', 'unsafe-eval', hashes or nonces;
  * CSS, JS, fonts and images are cached as immutable in _headers; pages load images
    with ?v= and the current hash of the file, and no file under /fonts/ changed
    under the same name since the last release;
  * no site files lie in the root of the repository instead of public/;
  * nothing published changed since release.py last moved the dates
    (scripts/release-fingerprint.txt), so lastmod and "Last updated" stay true.

"Today" is the date in Warsaw, the same clock release.py writes the dates with.
"""
import datetime as dt
import hashlib
import json
import pathlib
import re
import struct
import sys
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit

ROOT = pathlib.Path(__file__).resolve().parents[1] / "public"
FINGERPRINT = pathlib.Path(__file__).resolve().parent / "release-fingerprint.txt"
SITE = "https://stanislavkazanov.com"
STYLESHEET = "/css/site.css"
VERSIONED = ("/css/site.css", "/js/site.js")
IMMUTABLE_DIRS = ("fonts/",)  # no ?v=: a changed font needs a new name
# A site-relative /img/ address in a page (absolute addresses in JSON-LD and og: tags are left alone).
IMAGE_REF = re.compile(r"(?<![\w.])(/img/[\w.-]+\.(?:avif|jpe?g|png|webp|svg))(\?v=[0-9a-f]*)?(?=[\"'\s,])")
IMMUTABLE_RULES = ("/css/*", "/js/*", "/fonts/*", "/img/*")
errors, warnings = [], []

try:
    from zoneinfo import ZoneInfo

    TZ = ZoneInfo("Europe/Warsaw")
except Exception:  # no tz database: both scripts fall back to UTC together
    TZ = dt.timezone.utc


def now():
    """The current time in Warsaw. release.py uses this too, so both agree on the date."""
    return dt.datetime.now(TZ).replace(microsecond=0)


def fail(message):
    errors.append(message)


def warn(message):
    warnings.append(message)


class Page(HTMLParser):
    def __init__(self, name):
        super().__init__(convert_charrefs=True)
        self.name = name
        self.ids, self.refs, self.anchors, self.imgs, self.meta, self.props = set(), [], [], [], {}, {}
        self.links, self.hrefs, self.inline_scripts, self.styles = [], [], 0, 0
        self.title, self._in_title, self._script_type, self._picture = "", False, None, None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            self.ids.add(a["id"])
        for name in a:
            if name == "style":
                fail(f"{self.name}: inline style attribute on <{tag}>")
            if name.startswith("on"):
                fail(f"{self.name}: inline event handler {name} on <{tag}>")
        for name in ("href", "src"):
            if a.get(name):
                self.refs.append((tag, a[name]))
        for name in ("srcset", "imagesrcset"):
            for url, _ in srcset(a.get(name)):
                self.refs.append((tag, url))
        if tag == "a" and a.get("href"):
            self.hrefs.append(a["href"])
            if a["href"].startswith("#") and len(a["href"]) > 1:
                self.anchors.append(a["href"][1:])
        if tag == "picture":
            self._picture = []
        if tag == "source" and self._picture is not None:
            self._picture.append(a)
        if tag == "img":
            self.imgs.append((a, list(self._picture or [])))
        if tag == "meta" and "name" in a:
            self.meta[a["name"]] = a.get("content", "")
        if tag == "meta" and "property" in a:
            self.props[a["property"]] = a.get("content", "")
            if a["property"] in ("og:image",):
                self.refs.append((tag, a.get("content", "")))
        if tag == "meta" and a.get("name") == "twitter:image":
            self.refs.append((tag, a.get("content", "")))
        if tag == "link":
            self.links.append(a)
        if tag == "style":
            self.styles += 1
        if tag == "title":
            self._in_title = True
        if tag == "script":
            self._script_type = a.get("type", "text/javascript") if "src" not in a else None

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        if tag == "script":
            self._script_type = None
        if tag == "picture":
            self._picture = None

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        if self._script_type and self._script_type != "application/ld+json" and data.strip():
            self.inline_scripts += 1


def srcset(value):
    """[(url, descriptor)] of a srcset attribute."""
    out = []
    for part in (value or "").split(","):
        bits = part.split()
        if bits:
            out.append((bits[0], bits[1] if len(bits) > 1 else ""))
    return out


def local_target(ref):
    """Map a reference to a file in public/, or None for external and special links."""
    parts = urlsplit(ref)
    if parts.scheme in ("mailto", "tel", "javascript", "data"):
        return None
    if parts.scheme in ("http", "https"):
        if f"{parts.scheme}://{parts.netloc}" != SITE:
            return None
    path = parts.path
    if not path:
        return None
    if not path.startswith("/"):
        path = "/" + path
    candidates = [ROOT / path.lstrip("/")]
    if path.endswith("/"):
        candidates = [ROOT / path.lstrip("/") / "index.html"]
    else:
        candidates.append(ROOT / (path.lstrip("/") + ".html"))
    return next((c for c in candidates if c.is_file()), False)


def asset_version(path):
    """Version string of a file that pages load with ?v=: the start of its SHA-256."""
    return hashlib.sha256((ROOT / path.lstrip("/")).read_bytes()).hexdigest()[:10]


def image_size(path):
    """(width, height) of a JPEG, PNG or AVIF file, or None for other formats."""
    data = path.read_bytes()
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", data[16:24])
    if data[4:12] in (b"ftypavif", b"ftypavis"):
        at = data.find(b"ispe")
        if at > 0:
            return struct.unpack(">II", data[at + 8 : at + 16])
        return None
    if data[:2] == b"\xff\xd8":
        i = 2
        while i < len(data) - 9:
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                height, width = struct.unpack(">HH", data[i + 5 : i + 9])
                return width, height
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                i += 2
                continue
            i += 2 + struct.unpack(">H", data[i + 2 : i + 4])[0]
    return None


def check_image_versions(name, text):
    """Images are cached for a year, so every address carries the hash of the file."""
    for m in IMAGE_REF.finditer(text):
        if (ROOT / m.group(1).lstrip("/")).is_file() and m.group(2) != f"?v={asset_version(m.group(1))}":
            fail(f"{name}: {m.group(1)} is loaded with {m.group(2) or 'no ?v='}, but the file changed; run `npm run release`")


def check_images(page):
    for img, sources in page.imgs:
        missing = [attr for attr in ("alt", "width", "height") if attr not in img]
        for attr in missing:
            fail(f"{page.name}: <img src={img.get('src')}> has no {attr}")
        if missing:
            continue
        want = int(img["width"]) / int(img["height"])
        candidates = [(img.get("src", ""), "")] + srcset(img.get("srcset"))
        for source in sources:
            candidates += srcset(source.get("srcset"))
        for url, descriptor in candidates:
            target = local_target(url)
            size = image_size(target) if target else None
            if not size:
                continue
            have = size[0] / size[1]
            if abs(want - have) / have > 0.01:
                fail(f"{page.name}: {url} is {size[0]}×{size[1]}, but the <img> says {img['width']}×{img['height']}")
            if descriptor.endswith("w") and int(descriptor[:-1]) != size[0]:
                fail(f"{page.name}: srcset says {url} is {descriptor} wide, the file is {size[0]}px")


def check_pages():
    pages = {}
    for file in sorted(ROOT.glob("*.html")):
        page = Page(file.name)
        text = file.read_text(encoding="utf-8")
        page.feed(text)
        pages[file.name] = page
        check_image_versions(file.name, text)
        for tag, ref in page.refs:
            if local_target(ref) is False:
                fail(f"{file.name}: <{tag}> points to a missing file: {ref}")
            parts = urlsplit(ref)
            if parts.path in VERSIONED and not parts.netloc:
                have = parse_qs(parts.query).get("v", [""])[0]
                if have != asset_version(parts.path):
                    fail(f"{file.name}: {parts.path} is loaded with ?v={have or '(none)'}, the file is now ?v={asset_version(parts.path)}; run `npm run release`")
        for anchor in page.anchors:
            if anchor not in page.ids:
                fail(f"{file.name}: link to #{anchor}, but no element has that id")
        check_images(page)
        if page.styles:
            fail(f"{file.name}: {page.styles} <style> block(s); styles go to {STYLESHEET} (the CSP allows 'self' only)")
        if page.inline_scripts:
            fail(f"{file.name}: {page.inline_scripts} inline script(s); move them to /js/ (the CSP allows 'self' only)")
        if not any(l.get("rel") == "stylesheet" and urlsplit(l.get("href", "")).path == STYLESHEET for l in page.links):
            fail(f"{file.name}: does not use {STYLESHEET}")
    return pages


def check_meta(pages):
    index, privacy, missing = pages["index.html"], pages.get("privacy.html"), pages.get("404.html")
    title = index.title.strip()
    if not 30 <= len(title) <= 65:
        fail(f"index.html: title is {len(title)} characters; keep it between 30 and 65")
    desc = index.meta.get("description", "")
    if not 70 <= len(desc) <= 160:
        fail(f"index.html: meta description is {len(desc)} characters; keep it between 70 and 160")
    canon = [l.get("href") for l in index.links if l.get("rel") == "canonical"]
    if canon != [SITE + "/"]:
        fail(f"index.html: canonical should be {SITE}/, found {canon}")
    if "noindex" in index.meta.get("robots", ""):
        fail("index.html: the home page is set to noindex")
    og = local_target(index.props.get("og:image", ""))
    if og:
        size = image_size(og)
        said = (int(index.props.get("og:image:width", 0)), int(index.props.get("og:image:height", 0)))
        if size and tuple(size) != said:
            fail(f"index.html: og:image is {size[0]}×{size[1]}, but og:image:width/height say {said[0]}×{said[1]}")
    for page in (privacy, missing):
        if not page:
            continue
        if "noindex" not in page.meta.get("robots", ""):
            fail(f"{page.name}: should carry noindex")
        if any(l.get("rel") == "canonical" for l in page.links):
            fail(f"{page.name}: a noindex page should not have a canonical link")


def jsonld():
    html = (ROOT / "index.html").read_text(encoding="utf-8")
    m = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
    if not m:
        fail("index.html: no JSON-LD block")
        return None
    try:
        return json.loads(m.group(1))
    except json.JSONDecodeError as e:
        fail(f"index.html: JSON-LD does not parse: {e}")
        return None


def node(data, kind):
    return next((x for x in (data or {}).get("@graph", []) if x.get("@type") == kind), {})


def nodes(data, kind):
    return [x for x in (data or {}).get("@graph", []) if x.get("@type") == kind]


def section(name):
    html = (ROOT / "index.html").read_text(encoding="utf-8")
    m = re.search(rf'<section id="{name}".*?</section>', html, re.S)
    return m.group(0) if m else ""


def writing_items():
    """{url: 'April 2026'} of the articles in #writing."""
    return dict(re.findall(r'<li[^>]*><a href="([^"]+)">.*?<span class="date">([^<]+)</span>', section("writing"), re.S))


def press_links():
    """URLs of the titled press items in #media (the "Also quoted in" line has no titles)."""
    return re.findall(r'<li><a href="([^"]+)"><span class="outlet">', section("media"))


def all_strings(value):
    if isinstance(value, dict):
        for v in value.values():
            yield from all_strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from all_strings(v)
    elif isinstance(value, str):
        yield value


def check_structured_data(data, index):
    if not data:
        return
    person, website = node(data, "Person"), node(data, "WebSite")
    person_id = person.get("@id")
    for key in ("name", "jobTitle", "url", "email", "sameAs", "worksFor"):
        if not person.get(key):
            fail(f"JSON-LD Person has no {key}")
    if not website.get("name") or website.get("url") != SITE + "/":
        fail("JSON-LD has no WebSite node with name and url (Google uses it for the site name)")
    for url in person.get("sameAs", []):
        if url not in index.hrefs:
            fail(f"JSON-LD sameAs {url} is not linked on the page")

    linked = writing_items()
    articles = {x.get("url"): x for x in nodes(data, "Article")}
    for url in sorted(set(linked) - set(articles)):
        fail(f"JSON-LD: article {url} is in #writing but not in the JSON-LD")
    for url in sorted(set(articles) - set(linked)):
        fail(f"JSON-LD: article {url} is in the JSON-LD but not in #writing")
    for url, article in articles.items():
        published = article.get("datePublished", "")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", published):
            fail(f"JSON-LD: article {url} has no datePublished (YYYY-MM-DD)")
        elif url in linked:
            shown = dt.datetime.strptime(linked[url].strip(), "%B %Y")
            if (shown.year, shown.month) != (int(published[:4]), int(published[5:7])):
                fail(f"JSON-LD: article {url} is dated {published}, the page says {linked[url]}")

    press = press_links()
    news = {x.get("url"): x for x in nodes(data, "NewsArticle")}
    for url in sorted(set(press) - set(news)):
        fail(f"JSON-LD: press item {url} is in #media but has no NewsArticle node")
    for url in sorted(set(news) - set(press)):
        fail(f"JSON-LD: NewsArticle {url} is not in #media")
    for url, item in news.items():
        if not item.get("headline") or not item.get("publisher", {}).get("name"):
            fail(f"JSON-LD: NewsArticle {url} needs a headline and a publisher name")
        if item.get("mentions", {}).get("@id") != person_id:
            fail(f"JSON-LD: NewsArticle {url} should mention {person_id}")

    for value in all_strings(data):
        if value.startswith(SITE + "/") and re.search(r"\.(jpe?g|png|avif|webp|svg)$", value):
            if local_target(value) is False:
                fail(f"JSON-LD names {value}, which is not a file of the site")


def check_llms(data, index):
    llms = ROOT / "llms.txt"
    if not llms.is_file():
        fail("llms.txt is missing")
        return
    text = llms.read_text(encoding="utf-8")
    person = node(data, "Person")
    for key in ("jobTitle", "email"):
        if person.get(key) and person[key] not in text:
            fail(f"llms.txt does not mention the {key} from the JSON-LD ({person[key]}); update it")
    for url in person.get("sameAs", []):
        if url not in text:
            fail(f"llms.txt does not list the profile {url}")
    for url in list(writing_items()) + press_links():
        if f"({url})" not in text:
            fail(f"llms.txt does not list {url}, which the home page shows")
    for url in (u.rstrip(".,;:") for u in re.findall(r"https?://[^\s)>\]]+", text)):
        if url.startswith(SITE):
            if local_target(url) is False:
                fail(f"llms.txt links to {url}, which is not a file of the site")
        elif url not in index.hrefs and url.rstrip("/") + "/" not in index.hrefs:
            fail(f"llms.txt links to {url}, which the home page does not link to (stale or a typo?)")


def check_dates(data, today):
    sitemap = (ROOT / "sitemap.xml").read_text(encoding="utf-8")
    lastmods = re.findall(r"<lastmod>([^<]+)</lastmod>", sitemap)
    if not lastmods:
        fail("sitemap.xml: no <lastmod>")
    for value in lastmods:
        try:
            if dt.date.fromisoformat(value[:10]) > today:
                fail(f"sitemap.xml: lastmod {value} is in the future")
        except ValueError:
            fail(f"sitemap.xml: lastmod {value} is not a date")
    for loc in re.findall(r"<image:loc>([^<]+)</image:loc>", sitemap):
        if not local_target(loc):
            fail(f"sitemap.xml: image {loc} is not a file of the site")
    if data:
        modified = node(data, "ProfilePage").get("dateModified", "")
        if lastmods and modified[:10] != lastmods[0][:10]:
            fail(f"dateModified {modified[:10]} in JSON-LD differs from lastmod {lastmods[0][:10]} in sitemap.xml; run `npm run release`")
    llms = re.search(r"^Last updated: (\d{4}-\d{2}-\d{2})$", (ROOT / "llms.txt").read_text(encoding="utf-8"), re.M)
    if not llms:
        fail("llms.txt: no 'Last updated: YYYY-MM-DD' line")
    elif lastmods and llms.group(1) != lastmods[0][:10]:
        fail(f"llms.txt says Last updated: {llms.group(1)}, sitemap.xml says {lastmods[0][:10]}; run `npm run release`")

    footer = re.search(r"©\s*(\d{4})", (ROOT / "index.html").read_text(encoding="utf-8"))
    if footer and int(footer.group(1)) != today.year:
        message = f"footer says © {footer.group(1)}, it is {today.year} now; run `npm run release`"
        # The first two weeks of January are a warning, so the year change does not break the scheduled checks.
        if int(footer.group(1)) == today.year - 1 and today.timetuple().tm_yday <= 14:
            warn(message)
        else:
            fail(message)

    sec = (ROOT / ".well-known" / "security.txt").read_text(encoding="utf-8")
    m = re.search(r"^Expires:\s*(\S+)", sec, re.M)
    if not m:
        fail("security.txt: no Expires field")
    else:
        left = (dt.date.fromisoformat(m.group(1)[:10]) - today).days
        if left < 30:
            fail(f"security.txt expires in {left} days; run `npm run release`")
        elif left < 90:
            warn(f"security.txt expires in {left} days")
        elif left > 366:
            fail("security.txt: Expires should be less than a year ahead (RFC 9116)")
    email = node(data, "Person").get("email")
    if email and f"mailto:{email}" not in sec:
        fail(f"security.txt: Contact is not mailto:{email}")


def header_rules():
    """{path pattern: [(header, value)]} from public/_headers, in file order."""
    rules, current = {}, None
    for line in (ROOT / "_headers").read_text(encoding="utf-8").split("\n"):
        if not line.strip() or line.strip().startswith("#"):
            continue
        if not line[0].isspace():
            current = rules.setdefault(line.strip(), [])
            continue
        if current is not None and ":" in line and not line.strip().startswith("!"):
            name, value = line.strip().split(":", 1)
            current.append((name.strip(), value.strip()))
    return rules


def check_headers():
    rules = header_rules()
    every = dict(rules.get("/*", []))
    csps = [v for k, v in rules.get("/*", []) if k.lower().startswith("content-security-policy")]
    if "Content-Security-Policy" not in every:
        fail("_headers: no Content-Security-Policy")
    for csp in csps:
        if re.search(r"'unsafe-(inline|eval|hashes)'|'sha(256|384|512)-|'nonce-", csp):
            fail("_headers: a CSP allows inline code (unsafe-*, a hash or a nonce); keep styles and scripts in files")
    for pattern in IMMUTABLE_RULES:
        cache = dict(rules.get(pattern, [])).get("Cache-Control", "")
        if "immutable" not in cache:
            fail(f"_headers: {pattern} should be cached as immutable (its files are versioned or renamed on change)")
    for pattern, headers in rules.items():
        for name, value in headers:
            if name.lower() == "link":
                for target in re.findall(r"<([^>]+)>", value):
                    if local_target(target) is False:
                        fail(f"_headers: Link for {pattern} points to a missing file: {target}")
    robots = (ROOT / "robots.txt").read_text(encoding="utf-8")
    if f"Sitemap: {SITE}/sitemap.xml" not in robots:
        fail("robots.txt: no Sitemap line")


def check_misplaced():
    """Site files uploaded to the root of the repository would never be published."""
    root = ROOT.parent
    names = [p.name for p in root.iterdir() if p.is_file() and p.suffix in (".html", ".css", ".jpg", ".png", ".avif", ".ico", ".svg", ".woff2")]
    names += [n for n in ("_headers", "robots.txt", "sitemap.xml", "llms.txt") if (root / n).is_file()]
    names += [f"{n}/" for n in ("img", "fonts", "press", "css", "js", ".well-known") if (root / n).is_dir()]
    for name in sorted(names):
        fail(f"{name} is in the root of the repository, where it is not published; move it to public/ or delete it")


# Dates, versions and other values that release.py writes itself are not content.
VOLATILE = [
    r'"dateModified":"[^"]*"',
    r"©\s*\d{4}",
    r"Last updated: (\d{1,2} [A-Z][a-z]+ \d{4}|\d{4}-\d{2}-\d{2})",
    r"\?v=[0-9a-f]+",
]
# Files and folders that are not part of what the dates describe. CSS, JS and fonts are
# covered by ?v= and the immutable check instead: a new stylesheet is not new content.
NOT_CONTENT = {"_headers", "404.html", "robots.txt", "sitemap.xml", ".well-known/security.txt"}
NOT_CONTENT_DIRS = ("css/", "js/", "fonts/")


def fingerprints():
    """{'site': hash, 'privacy': hash} of the published content, dates left out."""
    hashes = {"site": hashlib.sha256(), "privacy": hashlib.sha256()}
    for path in sorted(p for p in ROOT.rglob("*") if p.is_file()):
        name = path.relative_to(ROOT).as_posix()
        if name in NOT_CONTENT or name.startswith(NOT_CONTENT_DIRS):
            continue
        data = path.read_bytes()
        if path.suffix in (".html", ".txt", ".xml", ".css", ".js", ".svg"):
            text = data.decode("utf-8").replace("\r\n", "\n")
            for pattern in VOLATILE:
                text = re.sub(pattern, "", text)
            data = text.encode("utf-8")
        target = hashes["privacy" if name == "privacy.html" else "site"]
        target.update(name.encode() + b"\0" + hashlib.sha256(data).digest())
    return {key: h.hexdigest() for key, h in hashes.items()}


def immutable_hashes():
    """{path: sha256} of the files that are cached for a year under their name."""
    return {
        p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(ROOT.rglob("*"))
        if p.is_file() and p.relative_to(ROOT).as_posix().startswith(IMMUTABLE_DIRS)
    }


def recorded_fingerprints():
    """({'site': .., 'privacy': ..}, {path: sha256}) as release.py last wrote them."""
    plain, immutable = {}, {}
    if FINGERPRINT.is_file():
        for line in FINGERPRINT.read_text(encoding="utf-8").split("\n"):
            bits = line.split()
            if not bits or line.startswith("#"):
                continue
            if bits[0] == "immutable" and len(bits) == 3:
                immutable[bits[1]] = bits[2]
            elif len(bits) == 2:
                plain[bits[0]] = bits[1]
    return plain, immutable


def changed_immutables(recorded):
    return sorted(n for n, h in immutable_hashes().items() if n in recorded and recorded[n] != h)


def check_release():
    plain, immutable = recorded_fingerprints()
    for name in changed_immutables(immutable):
        fail(f"{name} changed under the same name; browsers cache it for a year, so give the new file a new name")
    if plain != fingerprints() or set(immutable) != set(immutable_hashes()):
        fail("the site changed since the dates were last updated; run `npm run release` and commit the result")


def main():
    today = now().date()
    if "--today" in sys.argv:
        today = dt.date.fromisoformat(sys.argv[sys.argv.index("--today") + 1])
    pages = check_pages()
    check_meta(pages)
    data = jsonld()
    check_structured_data(data, pages["index.html"])
    check_llms(data, pages["index.html"])
    check_dates(data, today)
    check_headers()
    check_misplaced()
    check_release()
    for message in warnings:
        print("warning:", message)
    for message in errors:
        print("error:", message)
    if errors:
        sys.exit(1)
    print(f"Site checks passed ({len(pages)} pages)")


if __name__ == "__main__":
    main()
