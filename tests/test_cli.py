"""Exercise the same script and arguments used in the README."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
CLI = HERE.parent / "releaseguard.py"
READY = HERE / "fixtures/ready"
DRIFT = HERE / "fixtures/drift"
PREVIEW = HERE / "fixtures/preview"
RC = "1.3.0-rc.1+build.007"
REPO = ("--repo", "sample/boat")


class AuditTests(unittest.TestCase):
    def audit(self, *args, code=0):
        proc = subprocess.run(
            [sys.executable, str(CLI), *args], text=True, capture_output=True, timeout=20
        )
        self.assertEqual(proc.returncode, code, proc.stdout + proc.stderr)
        if code == 2:
            self.assertIn("error:", proc.stderr)
        else:
            self.assertEqual(proc.stderr, "")
            self.assertIn("publication unverified", proc.stdout)
        return proc.stdout

    def copy_project(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        return shutil.copytree(READY, Path(temp.name) / "sample project")

    def test_published_evidence(self):
        args = ("1.2.3", READY, *REPO, "--expect", "published", "--tags", READY / "tags.txt")
        out = self.audit(*args)
        self.assertEqual(out, self.audit(*args))
        for expected in (
            "OK pyproject.toml:3", "OK package.json:3", "OK CHANGELOG.md:5",
            "OK README.md:4 - pip pin", "OK README.md:5 - npm pin",
            "OK README.md:8 - v1.2.3 present", "OK snapshot - v1.2.3 present",
        ):
            self.assertIn(expected, out)

    def test_wrong_version_and_missing_release_link(self):
        out = self.audit("1.2.3", DRIFT, *REPO, "--expect", "published",
                         "--tags", DRIFT / "tags.txt", code=1)
        self.assertIn("FAIL package.json:3 - version expected 1.2.3, found 1.2.2", out)
        self.assertIn("FAIL snapshot - v1.2.3 absent", out)
        self.assertIn("FAIL README.md:3 - release tag expected v1.2.3, found v1.2.4", out)
        self.assertIn("FAIL README.md:3 - v1.2.4 absent", out)
        self.assertIn("FAIL README.md:5 - npm pin expected 1.2.3, found 1.2.2", out)

    def test_no_evidence_is_unknown_for_published(self):
        out = self.audit("1.2.3", READY, *REPO, "--expect", "published", code=1)
        self.assertIn("UNKNOWN tag", out)
        self.assertIn("UNKNOWN README.md:8", out)

    def test_draft_tag_optional(self):
        root = self.copy_project()
        (root / "README.md").write_text("pip install paper-boat==1.2.3")
        self.assertIn("optional for draft", self.audit("1.2.3", root))

    def test_existing_link_needs_evidence_even_in_draft(self):
        out = self.audit("1.2.3", READY, *REPO, "--tags", DRIFT / "tags.txt", code=1)
        self.assertIn("FAIL README.md:8 - v1.2.3 absent", out)
        self.assertNotIn("FAIL snapshot", out)

    def test_prerelease_keeps_declared_stable_pins_and_files_unchanged(self):
        def contents():
            return {p.name: p.read_bytes() for p in PREVIEW.iterdir()}
        before = contents()
        args = (RC, PREVIEW, *REPO, "--tags", PREVIEW / "tags.txt")
        out = self.audit(*args, "--readme-version", "1.2.3")
        self.assertIn("OK README.md:6 - pip pin 1.2.3", out)
        self.assertNotIn("8.0.0", out)
        self.assertIn("FAIL README.md:6", self.audit(*args, code=1))
        self.assertEqual(contents(), before)

    def test_build_metadata_and_prerelease_order_are_exact(self):
        for other in ("1.3.0-rc.1+build.7", "1.3.0-1.rc+build.007", "1.3.0-RC.1+build.007"):
            with self.subTest(other=other):
                out = self.audit(other, PREVIEW, *REPO, code=1)
                self.assertIn(f"FAIL pyproject.toml:3 - project.version expected {other}, found {RC}", out)
                self.assertIn("FAIL CHANGELOG.md:3", out)

    def test_invalid_semver_and_options(self):
        for target in ("v1.2.3", "1.2", "01.2.3", "1.2.3-01", "1.2.3-rc..2",
                       "1.2.3-rc.01", "1.2.3+", "1.2.3-α", "１.2.3"):
            with self.subTest(target=target):
                self.audit(target, READY, code=2)
        self.audit("1.2.3", READY, "--tags", "tags.txt", "--git", code=2)

    def test_tag_prefix_is_exact(self):
        root = self.copy_project()
        tags = root / "tags.txt"
        tags.write_text("1.2.3\nv1.2.30\nv1.2.3-rc.1\n")
        out = self.audit("1.2.3", root, *REPO, "--tags", tags, "--expect", "published", code=1)
        self.assertIn("FAIL snapshot - v1.2.3 absent", out)

    def test_requires_project_for_github_links(self):
        self.assertIn("UNKNOWN README.md:8", self.audit("1.2.3", READY, code=1))

    def test_dynamic_version_and_duplicate_json_keys(self):
        root = self.copy_project()
        (root / "pyproject.toml").write_text('[project]\nname="paper-boat"\ndynamic=["version"]')
        (root / "package.json").write_text('{"version":"0.0.1","version":"1.2.3"}')
        out = self.audit("1.2.3", root, *REPO, code=1)
        self.assertIn("UNKNOWN pyproject.toml", out)
        self.assertIn("FAIL package.json", out)

    def test_missing_manifest_docs_and_snapshot(self):
        with tempfile.TemporaryDirectory() as temp:
            out = self.audit("1.2.3", temp, "--tags", Path(temp) / "missing", code=1)
            for name in ("project", "CHANGELOG.md", "README.md", "missing"):
                self.assertIn("UNKNOWN " + name, out)

    def test_first_heading_only_and_fenced_example_ignored(self):
        root = self.copy_project()
        (root / "CHANGELOG.md").write_text("~~~\n## 1.2.3\n~~~\n## 1.2.30\n## 1.2.3")
        out = self.audit("1.2.3", root, *REPO, code=1)
        self.assertIn("FAIL CHANGELOG.md:4 - first release expected 1.2.3, found 1.2.30", out)

    def test_unrelated_versions_and_unpinned_installs(self):
        root = self.copy_project()
        (root / "README.md").write_text("Python 3.11.0\nnpm i @sample/boat\npip install helper==0.1.0")
        self.assertIn("no matching pins", self.audit("1.2.3", root))

    def test_git_ignores_enclosing_repository(self):
        out = self.audit("1.2.3", READY, *REPO, "--git", code=1)
        self.assertIn("UNKNOWN git", out)

    def test_real_git_tag_listing_in_disposable_repository(self):
        root = self.copy_project()

        def git(*args):
            env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
            return subprocess.check_output(
                ["git", "-C", str(root), *args], text=True, env=env
            ).strip()

        git("init", "--quiet")
        args = ("1.2.3", root, *REPO, "--git", "--expect", "published")
        self.assertIn("FAIL git - v1.2.3 absent", self.audit(*args, code=1))
        blob = git("hash-object", "-w", "README.md")
        git("update-ref", "refs/tags/v1.2.3", blob)
        self.assertIn("OK git - v1.2.3 present", self.audit(*args))
        self.assertEqual(git("show-ref"), blob + " refs/tags/v1.2.3")


if __name__ == "__main__":
    result = unittest.main(exit=False).result
    sys.exit(0 if result.testsRun and result.wasSuccessful() and not result.skipped else 1)
