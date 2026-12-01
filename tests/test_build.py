from __future__ import annotations

import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import unittest
from contextlib import redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from corpuspack.build import assemble, checksums, export  # noqa: E402
from corpuspack.cli import main  # noqa: E402
from corpuspack.github import GitHub, GitHubError  # noqa: E402


class FakeProc:
    def __init__(self, out="", err="", code=0):
        self.stdout, self.stderr, self.returncode = out, err, code


class GitHubClientTests(unittest.TestCase):
    def test_paginate_stops_on_short_page(self):
        pages = {1: [{"n": 1}, {"n": 2}], 2: [{"n": 3}]}

        def runner(cmd, **kwargs):
            import re
            arg = [c for c in cmd if "page=" in c][0]
            page = int(re.search(r"[?&]page=(\d+)", arg).group(1))
            return FakeProc(json.dumps(pages.get(page, [])))

        gh = GitHub(runner=runner)
        self.assertEqual([x["n"] for x in gh.paginate("repos/o/r/pulls", per_page=2)], [1, 2, 3])

    def test_api_raises_on_failure(self):
        gh = GitHub(runner=lambda *a, **k: FakeProc(err="boom", code=1))
        with self.assertRaises(GitHubError):
            gh.api("repos/o/r")


class StubGH:
    def repo(self, owner, name):
        return {"html_url": f"https://github.com/{owner}/{name}", "license": {"spdx_id": "MIT"},
                "default_branch": "main", "created_at": "2026-08-01T00:00:00Z", "size": 10}

    def languages(self, owner, name):
        return {"TypeScript": 1000, "Python": 250}

    def pulls(self, owner, name):
        return [{"number": 1, "title": "first", "body": "why", "state": "closed",
                 "user": {"login": "sushant-me"}, "created_at": "2026-08-02",
                 "merged_at": "2026-08-03", "commits": 2, "additions": 10, "deletions": 1,
                 "changed_files": 2, "base": {"ref": "main"}, "head": {"ref": "feat"},
                 "html_url": "u"}]

    def reviews(self, owner, name, number):
        return []

    def review_comments(self, owner, name, number):
        return []


def make_repo(root: str) -> str:
    work = os.path.join(root, "repo")
    os.makedirs(work)
    run = lambda *a: subprocess.run(a, cwd=work, check=True, capture_output=True)
    run("git", "init", "-q")
    run("git", "config", "user.email", "dev@example.com")
    run("git", "config", "user.name", "dev")
    with open(os.path.join(work, "app.ts"), "w") as fh:
        fh.write("export const x = 1\n")
    with open(os.path.join(work, "contact.md"), "w") as fh:
        fh.write("Reach sushant@realdomain.com or +977 9812345678\n")
    with open(os.path.join(work, "photo.jpg"), "wb") as fh:
        fh.write(b"\xff\xd8\xff" + b"0" * 100)
    run("git", "add", ".")
    run("git", "commit", "-q", "-m", "init")
    return work


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.work = make_repo(self.root)
        self.out = os.path.join(self.root, "bundle")

    def tearDown(self):
        self.tmp.cleanup()

    def test_export_builds_verifiable_bundle(self):
        entry = export("sushant-me", "demo", self.work, self.out,
                       gh=StubGH(), gitleaks="no-such-binary")

        self.assertEqual(entry["prs_total"], 1)
        self.assertEqual(entry["prs_merged"], 1)
        self.assertEqual(entry["review_threads"], 0)  # zero is reported as zero
        self.assertEqual(entry["source_files"], 2)
        self.assertEqual(entry["binary_files_excluded"], 1)

        manifest = json.load(open(os.path.join(self.out, "manifest.json")))
        self.assertEqual(manifest["repo"]["license"], "MIT")

        pulls = [json.loads(x) for x in open(os.path.join(self.out, "pulls", "demo.jsonl"))]
        self.assertEqual(pulls[0]["title"], "first")
        self.assertEqual(open(os.path.join(self.out, "reviews", "demo.jsonl")).read(), "")

        excluded = open(os.path.join(self.out, "excluded-media.txt")).read()
        self.assertIn("photo.jpg", excluded)
        self.assertNotIn("app.ts", excluded)

        with tarfile.open(os.path.join(self.out, "code", "demo.tar.gz")) as tf:
            names = tf.getnames()
        self.assertTrue(any(n.endswith("app.ts") for n in names))
        self.assertFalse(any(n.endswith("photo.jpg") for n in names))

        checksums(self.out)
        for line in open(os.path.join(self.out, "SHA256SUMS")):
            digest, rel = line.split()
            self.assertEqual(hashlib.sha256(open(os.path.join(self.out, rel), "rb").read()).hexdigest(), digest)

        self.assertIn("NOT performed", open(os.path.join(self.out, "secret-scan.txt")).read())

        pii_text = open(os.path.join(self.out, "pii-scan.txt")).read()
        self.assertIn("2 match(es)", pii_text)
        self.assertNotIn("sushant@realdomain.com", pii_text)   # values are masked
        self.assertEqual(entry["pii_matches"], 2)


class AssembleTests(unittest.TestCase):
    def _bundle(self, root, name, prs, merged, reviews, lic="MIT"):
        d = os.path.join(root, name)
        os.makedirs(os.path.join(d, "code"))
        with open(os.path.join(d, "code", f"{name}.tar.gz"), "wb") as fh:
            fh.write(name.encode())
        manifest = {"generated": "2026-12-01", "repo": {
            "name": name, "license": lic, "prs_total": prs, "prs_merged": merged,
            "review_threads": reviews, "review_comments": 0, "source_files": 10,
            "binary_files_excluded": 2, "secret_findings": 0}}
        with open(os.path.join(d, "manifest.json"), "w") as fh:
            json.dump(manifest, fh)
        return d

    def test_assemble_sums_and_writes_readme(self):
        with tempfile.TemporaryDirectory() as root:
            a = self._bundle(root, "alpha", 5, 3, 0)
            b = self._bundle(root, "beta", 2, 2, 0, lic="Apache-2.0")
            out = os.path.join(root, "corpus")
            totals = assemble([a, b], out, name="demo")
            self.assertEqual(totals["repositories"], 2)
            self.assertEqual(totals["prs_total"], 7)
            self.assertEqual(totals["prs_merged"], 5)
            self.assertEqual(totals["licenses"], ["Apache-2.0", "MIT"])

            manifest = json.load(open(os.path.join(out, "manifest.json")))
            self.assertEqual(manifest["totals"]["prs_total"], 7)
            self.assertEqual(len(manifest["repositories"]), 2)

            readme = open(os.path.join(out, "README.md")).read()
            self.assertIn("alpha", readme)
            self.assertIn("beta", readme)
            self.assertIn("7 PRs", readme)

            checksums(out)
            for line in open(os.path.join(out, "SHA256SUMS")):
                digest, rel = line.split()
                self.assertEqual(
                    hashlib.sha256(open(os.path.join(out, rel), "rb").read()).hexdigest(), digest)

            verify = os.path.join(out, "verify.sh")
            self.assertTrue(os.path.exists(verify))
            self.assertTrue(os.access(verify, os.X_OK))
            self.assertIn("sha256sum -c", open(verify).read())


class CliTests(unittest.TestCase):
    def test_cli_version(self):
        buf = io.StringIO()
        with redirect_stdout(buf), self.assertRaises(SystemExit) as ctx:
            main(["--version"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertIn("corpuspack", buf.getvalue())

    def test_cli_rejects_bad_repo(self):
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(SystemExit):
            main(["build", "not-a-repo", "--worktree", tmp, "--out", os.path.join(tmp, "o")])


if __name__ == "__main__":
    unittest.main()
