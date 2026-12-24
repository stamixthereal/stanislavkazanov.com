"""Tests of scripts/build.py and scripts/check_site.py: python3 -m unittest discover -s tests/scripts"""

import datetime as dt
import json
import pathlib
import re
import shutil
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import build  # noqa: E402
import check_site  # noqa: E402

WARSAW = dt.timezone(dt.timedelta(hours=1))
MONDAY = dt.datetime(2027, 1, 4, 7, 17, tzinfo=WARSAW)
LATER = dt.datetime(2027, 2, 8, 7, 17, tzinfo=WARSAW)


class Sandbox(unittest.TestCase):
    """A copy of public/ and content/ that a test may change."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = pathlib.Path(folder.name)
        shutil.copytree(ROOT / "public", self.root / "public")
        shutil.copytree(ROOT / "content", self.root / "content")

    def build(self, out="dist", now=MONDAY, previous=None):
        target = self.root / out
        changed = build.build(self.root / "public", self.root / "content", target, now, previous)
        return target, changed

    def edit(self, name, old, new):
        path = self.root / name
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        path.write_text(text.replace(old, new, 1), encoding="utf-8")

    def errors(self, folder, today=MONDAY):
        return check_site.Checks(folder, today.date()).run()


class BuildTest(Sandbox):
    def test_the_site_passes_its_checks(self):
        site, _ = self.build()
        self.assertEqual(self.errors(site), [])

    def test_a_changed_stylesheet_gets_a_new_name_and_no_new_date(self):
        first, _ = self.build("first")
        self.edit("public/css/site.css", "--radius: 18px", "--radius: 17px")
        second, changed = self.build("second", LATER, first)
        names = [next((folder / "css").iterdir()).name for folder in (first, second)]
        self.assertNotEqual(*names)
        self.assertIn(names[1], (second / "index.html").read_text(encoding="utf-8"))
        self.assertEqual(changed, set())
        self.assertIn("<lastmod>2027-01-04</lastmod>", (second / "sitemap.xml").read_text())

    def test_the_same_source_gives_the_same_files(self):
        first, _ = self.build("first")
        second, _ = self.build("second", MONDAY + dt.timedelta(days=7), first)
        for path in first.rglob("*"):
            if path.is_file():
                self.assertEqual(path.read_bytes(), (second / path.relative_to(first)).read_bytes(), path.name)

    def test_new_content_moves_the_dates_of_its_page_only(self):
        first, _ = self.build("first")
        self.edit("public/privacy.html", "very little to tell", "little to tell")
        second, changed = self.build("second", LATER, first)
        self.assertEqual(changed, {"privacy"})
        self.assertIn("Last updated: 8 February 2027", (second / "privacy.html").read_text(encoding="utf-8"))
        self.assertIn("<lastmod>2027-01-04</lastmod>", (second / "sitemap.xml").read_text())

    def test_a_new_picture_is_new_content(self):
        first, _ = self.build("first")
        shutil.copy(self.root / "public/img/stage-800.jpg", self.root / "public/img/work-800.jpg")
        second, changed = self.build("second", LATER, first)
        self.assertEqual(changed, {"site"})
        self.assertIn('"dateModified":"2027-02-08T', (second / "index.html").read_text(encoding="utf-8"))

    def test_the_year_and_the_expiry_move_on_their_own(self):
        first, _ = self.build("first")
        second, changed = self.build("second", dt.datetime(2028, 1, 3, 7, tzinfo=WARSAW), first)
        self.assertEqual(changed, set())
        self.assertIn("© 2028", (second / "index.html").read_text(encoding="utf-8"))
        self.assertIn("Expires: 2028-11-30", (second / ".well-known/security.txt").read_text())

    def test_an_article_appears_everywhere(self):
        self.edit(
            "content/site.toml",
            "[[articles]]",
            '[[articles]]\ntitle = "It’s <new> & “good”"\nurl = "https://example.com/new"\n'
            'outlet = "Example"\nkind = "Column"\ndate = 2027-01-02\n\n[[articles]]',
        )
        site, _ = self.build()
        page = (site / "index.html").read_text(encoding="utf-8")
        self.assertIn("It’s &lt;new&gt; &amp; “good”</span>", page)
        self.assertIn("January 2027", page)
        nodes = json.loads(re.search(r'ld\+json">(.*?)</script>', page, re.S)[1])["@graph"]
        article = next(node for node in nodes if node.get("url") == "https://example.com/new")
        self.assertEqual(article["headline"], "It's <new> & \"good\"")
        self.assertIn("(https://example.com/new) (Example, January 2027)", (site / "llms.txt").read_text(encoding="utf-8"))
        self.assertEqual(self.errors(site), [])

    def test_text_cannot_close_the_structured_data(self):
        self.edit("content/site.toml", 'title = "NIS2 implementation', 'title = "</script>NIS2 implementation')
        site, _ = self.build()
        self.assertNotIn("</script>NIS2", (site / "index.html").read_text(encoding="utf-8"))

    def test_mistakes_have_a_clear_message(self):
        mistakes = {
            "no url": ("content/site.toml", 'url = "https://innowise.com/expert-tips/nis2-poland/"\n', ""),
            "https://": ("content/site.toml", 'url = "https://tech.co', 'url = "http://tech.co'),
            "already in the file": ("content/site.toml", "https://innowise.com/blog/csrd-reporting/", "https://innowise.com/blog/esg-and-sustainability/"),
            "unknown field": ("content/site.toml", 'kind = "Expert tips"', 'kind = "Expert tips"\nmore = true'),
            "without quotes": ("content/site.toml", "date = 2026-04-29", 'date = "2026-04-29"'),
            "missing file: /img/nope.jpg": ("public/index.html", "/img/work-800.jpg", "/img/nope.jpg"),
            "{{nothing}}": ("public/llms.txt", "{{email}}", "{{nothing}}"),
        }
        for message, (name, old, new) in mistakes.items():
            with self.subTest(message):
                before = (self.root / name).read_text(encoding="utf-8")
                self.edit(name, old, new)
                with self.assertRaisesRegex(build.BuildError, re.escape(message)):
                    self.build()
                (self.root / name).write_text(before, encoding="utf-8")


class CheckSiteTest(Sandbox):
    def test_it_finds_what_breaks_a_page(self):
        problems = {
            "inline style": ("index.html", '<ul class="stats">', '<ul class="stats" style="color:red">'),
            "inline onclick": ("index.html", '<ul class="stats">', '<ul class="stats" onclick="x()">'),
            "an inline script": ("index.html", "</main>", "</main><script>x()</script>"),
            "/no-such-page does not exist": ("index.html", 'href="/privacy"', 'href="/no-such-page"'),
            "no element has that id": ("index.html", 'href="#work"', 'href="#nowhere"'),
            "needs alt, width and height": ("index.html", 'width="960" ', ""),
            "keep it between 30 and 65": ("index.html", "<title>", "<title>" + "x" * 60),
            "canonical": ("index.html", 'rel="canonical"', 'rel="alternate"'),
            "does not parse": ("index.html", '{"@context"', '"@context"'),
            "not linked on the home page": ("llms.txt", "https://t.me/stanislavkazanov", "https://t.me/other"),
            "needs noindex": ("privacy.html", "noindex, follow", "follow"),
            "contact is not the email": (".well-known/security.txt", "mailto:hello@", "mailto:bye@"),
            "mta-sts.txt": (".well-known/mta-sts.txt", "mode: testing", "mode: none"),
            "allows inline code": ("_headers", "style-src 'self'", "style-src 'self' 'unsafe-inline'"),
            "require-trusted-types-for": ("_headers", "require-trusted-types-for 'script'; ", ""),
            "cached as immutable": ("_headers", "/css/*\n  Cache-Control: public, max-age=31536000, immutable", "/css/*\n  X-Test: 1"),
            "placeholder": ("llms.txt", "# Stanislav", "# {{name}}"),
        }
        site, _ = self.build()
        for message, (name, old, new) in problems.items():
            with self.subTest(message):
                path = site / name
                before = path.read_text(encoding="utf-8")
                self.assertIn(old, before)
                path.write_text(before.replace(old, new, 1), encoding="utf-8")
                self.assertTrue(any(message in error for error in self.errors(site)), self.errors(site))
                path.write_text(before, encoding="utf-8")

    def test_it_finds_files_that_changed_under_their_name(self):
        site, _ = self.build()
        script = next((site / "js").iterdir())
        script.write_bytes(script.read_bytes() + b"\n")
        self.assertEqual(self.errors(site), [f"js/{script.name}: the name does not carry the hash of the file"])

    def test_it_warns_before_security_txt_expires(self):
        site, _ = self.build()
        self.assertTrue(any("security.txt" in error for error in self.errors(site, dt.datetime(2027, 11, 20, tzinfo=WARSAW))))


if __name__ == "__main__":
    unittest.main()
