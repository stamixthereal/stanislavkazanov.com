"""Tests of scripts/publish.sh against a repository on this computer instead of GitHub."""

import os
import pathlib
import shutil
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
WHO = ["-c", "user.name=Test", "-c", "user.email=test@example.com"]


class PublishTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = pathlib.Path(folder.name)
        self.github, self.checkout = self.root / "github.git", self.root / "checkout"
        self.run_git("init", "--quiet", "--bare", "--initial-branch=main", str(self.github), cwd=self.root)
        self.run_git("clone", "--quiet", str(self.github), str(self.checkout), cwd=self.root)
        shutil.copytree(ROOT / "scripts", self.checkout / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
        (self.checkout / ".gitignore").write_text("dist/\n")
        self.commit("First")
        self.site("Hello")

    def run_git(self, *arguments, cwd=None):
        result = subprocess.run(["git", *WHO, *arguments], cwd=cwd or self.checkout, check=True, capture_output=True, text=True)
        return result.stdout.strip()

    def commit(self, message):
        self.run_git("add", "--all")
        self.run_git("commit", "--quiet", "--allow-empty", "-m", message)
        self.run_git("push", "--quiet", "origin", "HEAD:main")

    def site(self, text):
        folder = self.checkout / "dist" / ".well-known"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "security.txt").write_text(text)
        (self.checkout / "dist" / "index.html").write_text(text)

    def tree(self):
        script = ["bash", "scripts/site_tree.sh", "dist"]
        return subprocess.run(script, cwd=self.checkout, check=True, capture_output=True, text=True).stdout.strip()

    def publish(self, tree=None):
        output = self.root / "output"
        output.write_text("")
        environment = {**os.environ, "REMOTE": str(self.github), "EXPECTED_TREE": tree or self.tree()}
        environment |= {"GITHUB_OUTPUT": str(output), "GH_TOKEN": "", "RETRY_DELAY": "0"}
        result = subprocess.run(["bash", "scripts/publish.sh"], cwd=self.checkout, env=environment, capture_output=True, text=True)
        return result.returncode, output.read_text().strip()

    def production(self, what="log --format=%s"):
        return self.run_git(*what.split(), "production", cwd=self.github).splitlines()

    def test_each_new_version_is_one_commit_with_the_site_only(self):
        main = self.run_git("rev-parse", "main", cwd=self.github)
        self.assertEqual(self.publish(), (0, "published=true"))
        self.site("Hello again")
        self.assertEqual(self.publish(), (0, "published=true"))
        self.assertEqual(len(self.production()), 2)
        self.assertEqual(self.production("ls-tree -r --name-only"), [".well-known/security.txt", "index.html"])
        self.assertEqual(self.run_git("rev-parse", "main", cwd=self.github), main, "main stays as it is")
        self.assertEqual(self.run_git("for-each-ref", "refs/candidates", cwd=self.github), "")

    def test_the_same_site_is_not_published_twice(self):
        self.publish()
        self.commit("Only the README changed")
        self.assertEqual(self.publish(), (0, "published=false"))
        self.assertEqual(len(self.production()), 1)

    def test_an_old_commit_leaves_the_work_to_the_newer_one(self):
        old = self.run_git("rev-parse", "HEAD")
        self.commit("Newer")
        self.run_git("checkout", "--quiet", old)
        self.assertEqual(self.publish(), (0, "published=false"))

    def test_files_that_were_not_tested_are_refused(self):
        tested = self.tree()
        (self.checkout / "dist" / "index.html").write_text("Something else")
        self.assertEqual(self.publish(tested), (1, ""))
        self.assertEqual(self.run_git("for-each-ref", cwd=self.github).count("production"), 0)

    def test_a_refused_push_fails_the_job(self):
        hook = self.github / "hooks" / "update"
        hook.write_text('#!/bin/sh\n[ "$1" != refs/heads/production ]\n')
        hook.chmod(0o755)
        self.assertEqual(self.publish(), (1, ""))


if __name__ == "__main__":
    unittest.main()
