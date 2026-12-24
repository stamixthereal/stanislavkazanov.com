#!/usr/bin/env python3
"""Checks of the built site in dist/, before anything is published. Standard library only.

  python3 scripts/check_site.py [folder]     # exit 1 and a list when something is wrong

  * every local link, image, stylesheet, script, preload and Link header points to a file
    that exists, and every #anchor to an element of its page;
  * the hash in a file name is the hash of the file, and the folders with such files are
    cached for a year;
  * no inline styles, scripts or event handlers: the CSP allows files of the site only;
  * every <img> has alt, width and height, and every file it can load has that shape;
  * title, description, canonical, robots and og:image; JSON-LD parses, its profiles are
    linked on the page;
  * security.txt has the contact email and does not expire soon; the MTA-STS policy names
    the mail servers of Cloudflare;
  * no {{placeholder}} is left, and no site file lies outside public/.

What build.py generates from one source (articles, press, dates) needs no comparison here.
"""
import datetime as dt
import hashlib
import json
import pathlib
import re
import struct
import sys
from html.parser import HTMLParser
from urllib.parse import urlsplit

ROOT = pathlib.Path(__file__).resolve().parents[1]
SITE = "https://stanislavkazanov.com"
HASHED_FOLDERS = ("css", "js", "img", "fonts")


class Page(HTMLParser):
    """What the checks need to know about one HTML file."""

    def __init__(self, path):
        super().__init__(convert_charrefs=True)
        self.name, self.problems = path.name, []
        self.ids, self.refs, self.hrefs, self.images = set(), [], [], []
        self.meta, self.canonical, self.title = {}, [], ""
        self.data = ""
        self._text, self._sources = None, []
        self.feed(path.read_text(encoding="utf-8"))

    def handle_starttag(self, tag, attributes):
        a = dict(attributes)
        self.ids.add(a.get("id"))
        self.problems += [f"inline {name} on <{tag}>" for name in a if name == "style" or name.startswith("on")]
        self.refs += [a[name] for name in ("href", "src") if a.get(name)]
        self.refs += [url for name in ("srcset", "imagesrcset") for url, _ in srcset(a.get(name))]
        self._text = None
        if tag == "a" and a.get("href"):
            self.hrefs.append(a["href"])
        elif tag == "meta":
            self.meta[a.get("name") or a.get("property")] = a.get("content", "")
        elif tag == "link" and a.get("rel") == "canonical":
            self.canonical.append(a.get("href"))
        elif tag == "style":
            self.problems.append("a <style> block")
        elif tag == "title":
            self._text = "title"
        elif tag == "script" and "src" not in a:
            self._text = "data" if a.get("type") == "application/ld+json" else "inline"
        elif tag == "picture":
            self._sources = []
        elif tag == "source":
            self._sources += srcset(a.get("srcset"))
        elif tag == "img":
            self.images.append((a, [(a.get("src", ""), "")] + srcset(a.get("srcset")) + self._sources))
            self._sources = []

    def handle_endtag(self, tag):
        self._text = None

    def handle_data(self, text):
        if self._text == "title":
            self.title += text
        elif self._text == "data":
            self.data += text
        elif self._text == "inline" and text.strip():
            self.problems.append("an inline script")


def srcset(value):
    """[(url, descriptor)] of a srcset attribute."""
    parts = [part.split() for part in (value or "").split(",")]
    return [(bits[0], bits[1] if len(bits) > 1 else "") for bits in parts if bits]


def image_size(path):
    """(width, height) of a JPEG, PNG or AVIF file, or None for other formats."""
    data = path.read_bytes()
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", data[16:24])
    if data[4:12] == b"ftypavif":
        at = data.find(b"ispe")
        return struct.unpack(">II", data[at + 8 : at + 16]) if at > 0 else None
    at = 2
    while data[:2] == b"\xff\xd8" and at + 9 < len(data):
        marker, length = data[at + 1], struct.unpack(">H", data[at + 2 : at + 4])[0]
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            return struct.unpack(">HH", data[at + 5 : at + 9])[::-1]
        at += 2 + length
    return None


class Checks:
    def __init__(self, folder, today):
        self.folder, self.today, self.errors = folder, today, []
        self.pages = {path.name: Page(path) for path in sorted(folder.glob("*.html"))}

    def fail(self, message):
        self.errors.append(message)

    def read(self, name):
        path = self.folder / name
        if not path.is_file():
            self.fail(f"{name} is missing")
            return ""
        return path.read_text(encoding="utf-8")

    def file(self, url):
        """The file behind an address of the site; None for other sites, False when there is none."""
        parts = urlsplit(url)
        if parts.scheme not in ("", "http", "https") or (parts.netloc and f"{parts.scheme}://{parts.netloc}" != SITE):
            return None
        if not parts.path:
            return None
        path = self.folder / parts.path.lstrip("/")
        candidates = [path / "index.html"] if parts.path.endswith("/") else [path, path.with_name(path.name + ".html")]
        return next((c for c in candidates if c.is_file()), False)

    def run(self):
        for name in ("index.html", "privacy.html", "404.html"):
            if name not in self.pages:
                self.fail(f"{name} is missing")
                return self.errors
        for page in self.pages.values():
            self.check_page(page)
        self.check_meta()
        self.check_structured_data()
        self.check_texts()
        self.check_headers()
        self.check_names()
        return self.errors

    def check_page(self, page):
        for problem in page.problems:
            self.fail(f"{page.name}: {problem}; styles go to site.css, scripts to site.js")
        for url in page.refs:
            if self.file(url) is False:
                self.fail(f"{page.name}: {url} does not exist")
        for href in page.hrefs:
            if href.startswith("#") and href[1:] not in page.ids:
                self.fail(f"{page.name}: a link to {href}, but no element has that id")
        for image, files in page.images:
            if not {"alt", "width", "height"} <= set(image):
                self.fail(f"{page.name}: <img src={image.get('src')}> needs alt, width and height")
                continue
            shape = int(image["width"]) / int(image["height"])
            for url, descriptor in files:
                path = self.file(url)
                size = image_size(path) if path else None
                if size and abs(shape * size[1] / size[0] - 1) > 0.01:
                    self.fail(f"{page.name}: {url} is {size[0]}×{size[1]}, not {image['width']}×{image['height']}")
                if size and descriptor.endswith("w") and int(descriptor[:-1]) != size[0]:
                    self.fail(f"{page.name}: srcset says {url} is {descriptor} wide, the file is {size[0]}px")

    def check_meta(self):
        index = self.pages["index.html"]
        for what, text, low, high in (("title", index.title, 30, 65), ("description", index.meta.get("description", ""), 70, 160)):
            if not low <= len(text) <= high:
                self.fail(f"index.html: the {what} has {len(text)} characters; keep it between {low} and {high}")
        if index.canonical != [SITE + "/"]:
            self.fail(f"index.html: canonical should be {SITE}/, found {index.canonical}")
        if "noindex" in index.meta.get("robots", ""):
            self.fail("index.html: the home page is set to noindex")
        for url in (index.meta.get("og:image", ""), index.meta.get("twitter:image", "")):
            if not self.file(url):
                self.fail(f"index.html: the preview image {url or '(none)'} does not exist")
        size = image_size(self.folder / "og.jpg") if (self.folder / "og.jpg").is_file() else None
        said = tuple(int(index.meta.get(f"og:image:{side}", 0)) for side in ("width", "height"))
        if size and size != said:
            self.fail(f"index.html: og.jpg is {size[0]}×{size[1]}, og:image:width and height say {said[0]}×{said[1]}")
        for name in ("privacy.html", "404.html"):
            if "noindex" not in self.pages[name].meta.get("robots", "") or self.pages[name].canonical:
                self.fail(f"{name}: needs noindex and no canonical link")

    def check_structured_data(self):
        index = self.pages["index.html"]
        try:
            nodes = json.loads(index.data)["@graph"]
        except (json.JSONDecodeError, KeyError) as error:
            self.fail(f"index.html: the JSON-LD does not parse: {error}")
            return
        kinds = {node["@type"]: node for node in nodes}
        required = {
            "Person": ("name", "jobTitle", "url", "email", "sameAs", "worksFor"),
            "WebSite": ("name", "url"),
            "ProfilePage": ("dateModified",),
        }
        for kind, keys in required.items():
            missing = [key for key in keys if not kinds.get(kind, {}).get(key)]
            if missing:
                self.fail(f"JSON-LD: {kind} has no {', '.join(missing)}")
        for url in kinds.get("Person", {}).get("sameAs", []):
            if url not in index.hrefs:
                self.fail(f"JSON-LD: the profile {url} is not linked on the page")

    def check_texts(self):
        index = self.pages["index.html"]
        linked = {url.rstrip("/") for url in index.hrefs}
        for name in ("llms.txt", "sitemap.xml"):
            for url in re.findall(r"https?://[^\s)<>\]]+", self.read(name)):
                url = url.rstrip(".,;:")
                if self.file(url) is False:
                    self.fail(f"{name}: {url} does not exist")
                elif name == "llms.txt" and not url.startswith(SITE) and url.rstrip("/") not in linked:
                    self.fail(f"llms.txt: {url} is not linked on the home page (old or a typo?)")
        if index.data and "@graph" in index.data:
            for url in re.findall(rf'"({re.escape(SITE)}/[^"#]+)"', index.data):
                if self.file(url) is False:
                    self.fail(f"JSON-LD: {url} does not exist")
        if f"Sitemap: {SITE}/sitemap.xml" not in self.read("robots.txt"):
            self.fail("robots.txt: no Sitemap line")
        security = self.read(".well-known/security.txt")
        expires = re.search(r"^Expires: (\d{4}-\d{2}-\d{2})", security, re.M)
        left = (dt.date.fromisoformat(expires[1]) - self.today).days if expires else 0
        if not 30 <= left <= 366:
            self.fail(f"security.txt: Expires should be 30 days to a year ahead (RFC 9116), it is {left} days")
        email = re.search(r"mailto:([^\"]+)", " ".join(index.hrefs + [""]))
        if not email or f"Contact: mailto:{email[1].split()[0]}" not in security:
            self.fail("security.txt: the contact is not the email address on the page")
        policy = dict(line.split(": ", 1) for line in self.read(".well-known/mta-sts.txt").splitlines() if ": " in line)
        mode = policy.pop("mode", None)
        if mode not in ("testing", "enforce") or not {"version": "STSv1", "mx": "*.mx.cloudflare.net"}.items() <= policy.items():
            self.fail("mta-sts.txt: needs version STSv1, mode testing or enforce, and mx *.mx.cloudflare.net")

    def check_headers(self):
        rules, current = {}, []
        for line in self.read("_headers").splitlines():
            if line.strip() and not line.startswith("#"):
                if line[0].isspace():
                    current.append(line.strip())
                else:
                    current = rules.setdefault(line.strip(), [])
        csp = next((h for h in rules.get("/*", []) if h.startswith("Content-Security-Policy: ")), "")
        for part in ("default-src 'none'", "require-trusted-types-for 'script'", "frame-ancestors 'none'"):
            if part not in csp:
                self.fail(f"_headers: the CSP has no {part}")
        if re.search(r"'unsafe-|'sha\d|'nonce-|\*", csp):
            self.fail("_headers: the CSP allows inline code or any host; keep styles and scripts in files")
        for folder in HASHED_FOLDERS:
            if not any("immutable" in header for header in rules.get(f"/{folder}/*", [])):
                self.fail(f"_headers: /{folder}/* should be cached as immutable")
        for target in re.findall(r"Link: <([^>]+)>", "\n".join(h for rule in rules.values() for h in rule)):
            if not self.file(target):
                self.fail(f"_headers: a Link header points to {target}, which does not exist")

    def check_names(self):
        for folder in HASHED_FOLDERS:
            for path in sorted((self.folder / folder).glob("*")):
                if path.suffix == ".txt":
                    continue
                if f".{hashlib.sha256(path.read_bytes()).hexdigest()[:10]}." not in path.name:
                    self.fail(f"{folder}/{path.name}: the name does not carry the hash of the file")
        for path in self.folder.rglob("*"):
            text = path.suffix in (".html", ".txt", ".xml") or path.name == "_headers"
            if text and "{{" in path.read_text(encoding="utf-8"):
                self.fail(f"{path.name}: a {{{{placeholder}}}} is left")


def misplaced(root):
    """Site files uploaded next to public/ instead of into it would never be published."""
    kinds = {".html", ".css", ".jpg", ".png", ".avif", ".ico", ".svg", ".woff2"}
    names = {"_headers", "robots.txt", "sitemap.xml", "llms.txt", "img", "fonts", "press", "css", "js", ".well-known"}
    return sorted(p.name for p in root.iterdir() if p.name in names or (p.is_file() and p.suffix in kinds))


def main():
    folder = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "dist"
    checks = Checks(folder, dt.datetime.now(dt.UTC).date())
    errors = checks.run()
    errors += [f"{name} lies in the root of the repository; move it to public/ or delete it" for name in misplaced(ROOT)]
    for message in errors:
        print("error:", message)
    if errors:
        sys.exit(1)
    print(f"Site checks passed ({len(checks.pages)} pages)")


if __name__ == "__main__":
    main()
