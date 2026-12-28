"""Exercise the same script and arguments used in the README."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZIP_BZIP2, ZIP_DEFLATED, ZipFile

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
            if "--json" in args:
                report = json.loads(proc.stdout)
                self.assertEqual(report["publication"], "unverified")
                self.assertEqual(report["exit_code"], code)
            else:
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
        self.assertIn("INVALID package.json", out)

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

    def test_four_space_marker_keeps_heading_inside_fence(self):
        root = self.copy_project()
        shutil.copyfile(HERE / "fixtures/fence-changelog.md", root / "CHANGELOG.md")
        out = self.audit("1.2.3", root, *REPO, "--expect", "published",
                         "--tags", root / "tags.txt", code=1)
        self.assertIn("FAIL CHANGELOG.md:5 - first release expected 1.2.3, found 1.2.4", out)
        self.assertNotIn("CHANGELOG.md:3", out)

    def test_fence_closure_requires_matching_marker_and_valid_indentation(self):
        root = self.copy_project()
        changelog = root / "CHANGELOG.md"
        for marker in ("~", chr(96)):
            for indent in range(4):
                with self.subTest(marker=marker, indent=indent):
                    wrong = chr(96) if marker == "~" else "~"
                    close = " " * indent + marker * (4 + indent) + " \t"
                    changelog.write_text("\n".join((
                        marker * 4 + "markdown", wrong * 4, marker * 3,
                        marker * 4 + " text", "## [9.9.9]", close, "## [1.2.3]",
                    )))
                    out = self.audit("1.2.3", root, *REPO, "--tags", root / "tags.txt")
                    self.assertIn("OK CHANGELOG.md:7 - first release 1.2.3", out)

    def test_malformed_first_heading_blocks_older_valid_release(self):
        root = self.copy_project()
        changelog = root / "CHANGELOG.md"
        for heading in ("## [1.2.3", "## [1.2.3-rc.01]", "##"):
            with self.subTest(heading=heading):
                changelog.write_text(f"## [Unreleased]\n\n{heading}\n\n## [1.2.3]\n")
                out = self.audit("1.2.3", root, *REPO, "--tags", root / "tags.txt", code=1)
                self.assertIn("INVALID CHANGELOG.md:3", out)
                self.assertNotIn("OK CHANGELOG.md", out)

    def test_release_links_validate_path_and_semver(self):
        root = self.copy_project()
        readme = root / "README.md"
        base = "https://github.com/sample/boat/releases/"
        args = ("1.2.3", root, *REPO, "--tags", root / "tags.txt")
        for path in ("tag", "tag/", "tag/v1.2.3-rc.01", "tag/v1.2.3/extra",
                     "tag/v1.2.3%2Fextra", "download/v1.2.3/"):
            with self.subTest(path=path):
                readme.write_text(f"[Release]({base}{path})\n")
                out = self.audit(*args, code=1)
                self.assertIn("INVALID README.md:1", out)
                self.assertNotIn("FAIL README.md", out)
        readme.write_text(f"[Release]({base}tag/v1.2.3?from=docs)\n"
                          f"[Download]({base}download/v1.2.3/boat.zip)\n")
        out = self.audit(*args)
        for line in (1, 2):
            self.assertIn(f"OK README.md:{line} - v1.2.3 present", out)

    def test_unrelated_versions_and_unpinned_installs(self):
        root = self.copy_project()
        (root / "README.md").write_text("Python 3.11.0\nnpm i @sample/boat\npip install helper==0.1.0")
        self.assertIn("no matching pins", self.audit("1.2.3", root))

    def test_version_matches_manifest(self):
        import tomllib

        with (CLI.parent / "pyproject.toml").open("rb") as stream:
            version = tomllib.load(stream)["project"]["version"]
        out = subprocess.check_output([sys.executable, str(CLI), "--version"], text=True)
        self.assertEqual(out, f"ReleaseGuard {version}\n")

    def test_json_report_is_deterministic_and_reports_local_evidence(self):
        args = ("--json", "1.2.3", READY, *REPO, "--expect", "published",
                "--tags", READY / "tags.txt")
        out = self.audit(*args)
        self.assertEqual(out, self.audit(*args))
        report = json.loads(out)
        self.assertEqual(report["schema_version"], 1)
        self.assertEqual(report["expectation"], "published")
        self.assertEqual(report["tag_evidence"], {"source": "snapshot", "available": True})
        self.assertIn({
            "status": "OK", "location": "README.md:8", "check": "local_tag",
            "message": "v1.2.3 present in local evidence",
        }, report["findings"])

    def test_json_keeps_invalid_unknown_and_drift_distinct(self):
        root = self.copy_project()
        (root / "CHANGELOG.md").write_text("## 1.2.4\n\n## 1.2.3\n")
        (root / "tags.txt").write_text("v1.2.3\nrefs/tags/v1.2.4\n")
        args = ("--json", "1.2.3", root, *REPO, "--expect", "published",
                "--tags", root / "tags.txt")
        for invalid in ('{"version":', '{"version":"1.2.3","ignored":NaN}',
                        '{"version":"1.2.3","ignored":Infinity}',
                        '{"version":"1.2.3","ignored":-Infinity}',
                        '{"version":"1.2.3","ignored":1e999}'):
            with self.subTest(invalid=invalid):
                (root / "package.json").write_text(invalid)
                report = json.loads(self.audit(*args, code=1))
                self.assertFalse(report["tag_evidence"]["available"])
                checks = {(f["location"], f["status"]) for f in report["findings"]}
                self.assertIn(("CHANGELOG.md:1", "FAIL"), checks)
                self.assertTrue(any(p.startswith("package.json") and s == "INVALID" for p, s in checks))
                self.assertIn(("snapshot", "INVALID"), checks)
                self.assertIn(("snapshot", "UNKNOWN"), checks)

    def test_historical_link_can_exist_and_still_drift(self):
        root = self.copy_project()
        with (root / "README.md").open("a") as stream:
            stream.write("\n[Old](https://github.com/sample/boat/releases/tag/v1.2.2)\n")
        args = ("--json", "1.2.3", root, *REPO, "--tags", root / "tags.txt")
        report = json.loads(self.audit(*args, code=1))
        checks = {(f["check"], f["status"]) for f in report["findings"] if f["location"] == "README.md:10"}
        self.assertEqual(checks, {("release tag", "FAIL"), ("local_tag", "OK")})

    def test_json_stable_pin_is_explicit(self):
        args = ("--json", RC, PREVIEW, *REPO, "--tags", PREVIEW / "tags.txt",
                "--readme-version", "1.2.3")
        report = json.loads(self.audit(*args))
        self.assertEqual(report["readme_version"], "1.2.3")
        self.assertFalse(any(f["status"] in {"FAIL", "INVALID", "UNKNOWN"} for f in report["findings"]))

    def test_oversize_snapshot_is_unknown_even_if_it_starts_with_target(self):
        root = self.copy_project()
        tags = root / "tags.txt"
        tags.write_bytes(b"v1.2.3\n" + b"x" * (1024 * 1024))
        out = self.audit("1.2.3", root, *REPO, "--tags", tags, "--expect", "published", code=1)
        self.assertIn("UNKNOWN tags.txt - file exceeds 1 MiB", out)
        self.assertNotIn("v1.2.3 present", out)

    def check_export(self, path, status, message, *, commit="1" * 40):
        out = self.audit("--json", "1.2.3", READY, *REPO, "--expect", "published",
                         "--tags", READY / "tags.txt", "--release-evidence", path,
                         "--commit", commit, code=int(status != "OK"))
        report = json.loads(out)
        findings = [f for f in report["findings"] if f["check"] == "release_evidence"]
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["status"], status)
        self.assertIn(message, findings[0]["message"])

    def test_export_binds_lightweight_and_nested_annotated_tags(self):
        for kind in ("lightweight", "annotated"):
            self.check_export(READY / f"release-{kind}.json", "OK", "matched as captured")

    def test_export_requires_full_commit_and_published_expectation(self):
        evidence = READY / "release-lightweight.json"
        self.audit("1.2.3", READY, *REPO, "--release-evidence", evidence, code=2)
        self.audit("1.2.3", READY, *REPO, "--expect", "published",
                   "--release-evidence", evidence, "--commit", "123abcd", code=2)
        self.audit("1.2.3", READY, *REPO, "--expect", "published",
                   "--commit", "1" * 40, code=2)

    def test_export_wrong_commit_ignores_target_commitish(self):
        root = self.copy_project()
        path = root / "release-annotated.json"
        data = json.loads(path.read_text())
        data["release"]["target_commitish"] = "9" * 40
        path.write_text(json.dumps(data))
        self.check_export(path, "FAIL", "resolves to", commit="9" * 40)

    def test_export_draft_and_published_prerelease(self):
        root = self.copy_project()
        path = root / "release-lightweight.json"
        data = json.loads(path.read_text())
        data["release"].update(draft=True, published_at=None)
        path.write_text(json.dumps(data))
        self.check_export(path, "FAIL", "draft release")
        data["release"].update(draft=False, prerelease=True, published_at=data["captured_at"])
        path.write_text(json.dumps(data))
        self.check_export(path, "OK", "prerelease matched as captured")

    def test_export_rejects_other_repository_release_and_ref(self):
        root = self.copy_project()
        path = root / "release-lightweight.json"
        for field, value, message in (
            (("repository",), "sample/other", "repository differs"),
            (("release", "tag_name"), "v1.2.30", "release record does not name"),
            (("ref", "ref"), "refs/tags/v1.2.30", "ref record does not name"),
        ):
            with self.subTest(field=field):
                data = json.loads((READY / path.name).read_text())
                if len(field) == 1:
                    data[field[0]] = value
                else:
                    data[field[0]][field[1]] = value
                path.write_text(json.dumps(data))
                self.check_export(path, "FAIL", message)

    def test_export_missing_or_invalid_chain_remains_unknown(self):
        root = self.copy_project()
        path = root / "release-annotated.json"
        self.check_export(root / "absent.json", "UNKNOWN", "export unavailable")
        original = json.loads(path.read_text())["tag_objects"]
        cycle = [original[0], {"sha": "3" * 40, "object": {"type": "tag", "sha": "2" * 40}}]
        for chain in ([], original[:1], original[::-1], cycle, original * 5, original + original):
            with self.subTest(chain=chain):
                data = json.loads((READY / path.name).read_text())
                data["tag_objects"] = chain
                path.write_text(json.dumps(data))
                self.check_export(path, "UNKNOWN", "invalid or incomplete")
        data = json.loads((READY / path.name).read_text())
        data["captured_at"] = "2026-02-30T12:00:00Z"
        path.write_text(json.dumps(data))
        self.check_export(path, "UNKNOWN", "invalid or incomplete")

    def test_wheel_metadata(self):
        root = self.copy_project()
        args = ("1.2.3", root, *REPO, "--tags", root / "tags.txt")
        for filename, version, name, expected, message in (
            ("paper_boat-1.2.3", "1.2.3", "paper-boat", "OK", "Version 1.2.3"),
            ("paper_boat-1.2.2", "1.2.2", "paper-boat", "FAIL", "expected 1.2.3, found 1.2.2"),
            ("paper_boat-1.2.3", "1.2.2", "paper-boat", "FAIL", "filename disagrees"),
            ("other-1.2.3", "1.2.3", "other", "FAIL", "Python project name"),
            ("paper_boat-1.2.3rc1", "1.2.3rc1", "paper-boat", "UNKNOWN", "normalization"),
        ):
            with self.subTest(filename=filename, version=version, name=name):
                path = root / f"{filename}-py3-none-any.whl"
                with ZipFile(path, "w", ZIP_DEFLATED) as wheel:
                    wheel.writestr(f"{filename}.dist-info/METADATA",
                                   f"Metadata-Version: 2.4\nName: {name}\nVersion: {version}\n")
                out = self.audit(*args, "--wheel", path, code=int(expected != "OK"))
                self.assertIn(f"{expected} wheel", out)
                self.assertIn(message, out)

    def test_multiple_wheels_report_all_inputs_in_order(self):
        root = self.copy_project()
        missing = root / "paper_boat-1.2.3-cp311-cp311-win_amd64.whl"
        wheels = []
        for version in ("1.2.2", "1.2.3"):
            path = root / f"paper_boat-{version}-py3-none-any.whl"
            with ZipFile(path, "w", ZIP_DEFLATED) as wheel:
                wheel.writestr(f"paper_boat-{version}.dist-info/METADATA",
                               f"Metadata-Version: 2.4\nName: paper-boat\nVersion: {version}\n")
            wheels.append(path)
        args = ("1.2.3", root, *REPO, "--tags", root / "tags.txt")
        args += tuple(value for path in (missing, *wheels) for value in ("--wheel", path))
        text = self.audit(*args, code=1)
        findings = json.loads(self.audit("--json", *args, code=1))["findings"]
        wheel_findings = [item for item in findings if item["check"] == "wheel_metadata"]
        self.assertEqual([item["status"] for item in wheel_findings], ["UNKNOWN", "FAIL", "OK"])
        for index, (item, path) in enumerate(zip(wheel_findings, (missing, *wheels)), 1):
            self.assertEqual(item["location"], f"wheel #{index} ({ascii(path.name)})")
            self.assertIn(f"{item['status']} {item['location']} - {item['message']}", text)
        self.audit("1.2.3", root, *REPO, "--tags", root / "tags.txt",
                   "--wheel", wheels[-1], "--wheel", wheels[-1])

    def test_wheel_metadata_guards(self):
        root = self.copy_project()
        path = root / "paper_boat-1.2.3-py3-none-any.whl"
        args = ("1.2.3", root, *REPO, "--tags", root / "tags.txt", "--wheel", path)
        filename = "paper_boat-1.2.3.dist-info/METADATA"
        metadata = "Metadata-Version: 2.4\nName: paper-boat\nVersion: 1.2.3\n"
        self.assertIn("UNKNOWN wheel", self.audit(*args, code=1))
        for label, extra, contents, status, compression in (
            ("missing", None, None, "UNKNOWN", ZIP_DEFLATED),
            ("ambiguous", "other-1.2.3.dist-info/METADATA", metadata, "INVALID", ZIP_DEFLATED),
            ("outside", "../payload", metadata, "INVALID", ZIP_DEFLATED),
            ("compression", None, metadata, "UNKNOWN", ZIP_BZIP2),
            ("duplicate field", None, metadata + "Version: 1.2.3\n", "INVALID", ZIP_DEFLATED),
            ("oversize", None, metadata + "x" * (256 * 1024), "UNKNOWN", ZIP_DEFLATED),
            ("future", None, metadata.replace("2.4", "3.0"), "UNKNOWN", ZIP_DEFLATED),
        ):
            with self.subTest(label=label):
                with ZipFile(path, "w", compression) as wheel:
                    if contents is not None:
                        wheel.writestr(filename, contents)
                    if extra:
                        wheel.writestr(extra, "ignored")
                self.assertIn(status + " wheel", self.audit(*args, code=1))
        with path.open("wb") as stream:
            stream.truncate(16 * 1024 * 1024 + 1)
        self.assertIn("wheel exceeds 16 MiB", self.audit(*args, code=1))

    def test_git_ignores_enclosing_repository(self):
        out = self.audit("1.2.3", READY, *REPO, "--git", code=1)
        self.assertIn("UNKNOWN git", out)

    def git(self, root, *args):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        return subprocess.check_output(
            ["git", "-C", str(root), *args], encoding="utf-8", env=env
        ).strip()

    def test_real_git_tag_listing_in_disposable_repository(self):
        root = self.copy_project()
        self.git(root, "init", "--quiet")
        args = ("1.2.3", root, *REPO, "--git", "--expect", "published")
        self.assertIn("FAIL git - v1.2.3 absent", self.audit(*args, code=1))
        blob = self.git(root, "hash-object", "-w", "README.md")
        self.git(root, "update-ref", "refs/tags/v1.2.3", blob)
        self.assertIn("OK git - v1.2.3 present", self.audit(*args))
        self.assertEqual(self.git(root, "show-ref"), blob + " refs/tags/v1.2.3")

    def test_git_does_not_split_unicode_tag_names(self):
        root = self.copy_project()
        self.git(root, "init", "--quiet")
        blob = self.git(root, "hash-object", "-w", "README.md")
        self.git(root, "update-ref", "refs/tags/v1.2.3\u0085suffix", blob)
        args = ("--json", "1.2.3", root, *REPO, "--expect", "published")
        report = json.loads(self.audit(*args, "--git", code=1))
        self.assertTrue(report["tag_evidence"]["available"])
        self.assertIn({
            "status": "FAIL", "location": "git", "check": "local_tag",
            "message": "v1.2.3 absent from local evidence, check tag list or reference",
        }, report["findings"])
        tags = root / "tags.txt"
        tags.write_text("v1.2.3\u0085suffix\n", encoding="utf-8")
        snapshot = json.loads(self.audit(*args, "--tags", tags, code=1))
        local_findings = lambda r: [(f["status"], f["message"]) for f in r["findings"]
                                    if f["check"] == "local_tag"]
        self.assertEqual(local_findings(report), local_findings(snapshot))

    def test_git_ignores_enclosing_repository_with_invalid_marker(self):
        root = self.copy_project()
        parent = root.parent
        self.git(parent, "init", "--quiet")
        blob = self.git(parent, "hash-object", "-w", str(root / "README.md"))
        self.git(parent, "update-ref", "refs/tags/v1.2.3", blob)
        (root / ".git").mkdir()
        args = ("--json", "1.2.3", root, *REPO, "--git", "--expect", "published")
        report = json.loads(self.audit(*args, code=1))
        self.assertFalse(report["tag_evidence"]["available"])
        self.assertTrue(any(f["status"] == "UNKNOWN" and f["location"] == "git"
                            for f in report["findings"]))


if __name__ == "__main__":
    result = unittest.main(exit=False).result
    sys.exit(0 if result.testsRun and result.wasSuccessful() and not result.skipped else 1)
