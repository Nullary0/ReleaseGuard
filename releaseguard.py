"""Read-only checks for a single, explicit release version."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import tomllib
from urllib.parse import unquote

NUMBER = r"(?:0|[1-9][0-9]*)"
IDENT = r"[A-Za-z0-9-]+"
SEMVER = re.compile(
    rf"{NUMBER}\.{NUMBER}\.{NUMBER}"
    rf"(?:-(?P<pre>{IDENT}(?:\.{IDENT})*))?"
    rf"(?:\+{IDENT}(?:\.{IDENT})*)?"
)


def version(value):
    match = SEMVER.fullmatch(value)
    if match:
        parts = (match["pre"] or "").split(".")
        if not any(p.isdigit() and len(p) > 1 and p.startswith("0") for p in parts):
            return value
    raise argparse.ArgumentTypeError("use exact SemVer, e.g. 1.2.3 or 1.2.3-rc.1")


class Report:
    def __init__(self):
        self.failed = False

    def add(self, status, location, message):
        print(f"{status} {location} - {message}")
        if status in {"FAIL", "UNKNOWN"}:
            self.failed = True

    def compare(self, location, field, actual, expected):
        if actual == expected:
            self.add("OK", location, f"{field} {expected}")
        else:
            found = "invalid version"
            if isinstance(actual, str) and SEMVER.fullmatch(actual.removeprefix("v")):
                found = actual
            self.add("FAIL", location, f"{field} expected {expected}, found {found}")


def read(path, report):
    try:
        if not path.is_symlink() and path.is_file():
            return path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError):
        pass
    report.add("UNKNOWN", path.name, "provide a readable regular UTF-8 file")


def unique_keys(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("duplicate key")
    return result


def version_location(path, text):
    # A parser supplies the value. Only show a line for an unambiguous key.
    pattern = r'^\s*version\s*=' if path.suffix == ".toml" else r'"version"\s*:'
    lines = [n for n, line in enumerate(text.splitlines(), 1) if re.search(pattern, line)]
    return f"{path.name}:{lines[0]}" if len(lines) == 1 else path.name


def manifests(root, target, report):
    names = {}
    for filename in ("pyproject.toml", "package.json"):
        path = root / filename
        if not path.is_symlink() and not path.exists():
            continue
        python = filename == "pyproject.toml"
        tool = "pip" if python else "npm"
        names[tool] = None
        text = read(path, report)
        if text is None:
            continue
        field = "project.version" if python else "version"
        try:
            if python:
                data = tomllib.loads(text).get("project")
            else:
                data = json.loads(text, object_pairs_hook=unique_keys)
        except (ValueError, RecursionError) as error:
            line = getattr(error, "lineno", None)
            where = f"{filename}:{line}" if line else filename
            report.add("FAIL", where, "fix malformed manifest or duplicate keys")
            continue
        if not isinstance(data, dict):
            report.add("UNKNOWN", filename, f"provide a static {field}")
            continue
        name = data.get("name")
        if isinstance(name, str) and name:
            names[tool] = name
        dynamic = data.get("dynamic", [])
        if python and (not isinstance(dynamic, list) or "version" in dynamic):
            report.add("UNKNOWN", filename, "cannot verify dynamic project.version")
        elif "version" not in data:
            report.add("UNKNOWN", filename, f"provide a static {field}")
        else:
            report.compare(version_location(path, text), field, data["version"], target)
    if not names:
        report.add("UNKNOWN", "project", "provide pyproject.toml or package.json")
    return names


def check_changelog(root, target, report):
    text = read(root / "CHANGELOG.md", report)
    if text is None:
        return
    fence = None
    for n, line in enumerate(text.splitlines(), 1):
        if fence:
            if re.fullmatch(fence, line.strip()):
                fence = None
            continue
        marker = re.match(r"^ {0,3}(\x60{3,}|~{3,})", line)
        if marker:
            fence = marker[1][0] + "{" + str(len(marker[1])) + ",}"
            continue
        heading = re.match(r"^ {0,3}##\s+(.+)", line)
        if not heading:
            continue
        token = heading[1].split(maxsplit=1)[0] if heading[1].strip() else ""
        if token.startswith("[") and token.endswith("]"):
            token = token[1:-1]
        if token.lower() == "unreleased":
            continue
        report.compare(f"CHANGELOG.md:{n}", "first release", token.removeprefix("v"), target)
        return
    report.add("UNKNOWN", "CHANGELOG.md", f"add a ## [{target}] heading")


def get_tags(args, report):
    if args.tags is not None:
        text = read(args.tags, report)
        if text is None:
            return None
        tags = {line for line in text.splitlines() if line}
        if any(re.search(r"\s", tag) or tag.startswith("refs/") for tag in tags):
            report.add("UNKNOWN", "snapshot", "supply one short tag name per line")
            return None
        return tags
    if not args.git:
        return None
    if (args.root / ".git").exists():
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_ALLOW_PROTOCOL="", GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0")
        try:
            result = subprocess.run(
                ["git", "-C", str(args.root), "for-each-ref", "--format=%(refname:strip=2)", "refs/tags/"],
                check=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                env=env, timeout=10,
            )
            return set(result.stdout.decode("utf-8").splitlines())
        except (OSError, UnicodeError, subprocess.SubprocessError):
            pass
    report.add("UNKNOWN", "git", "run at a Git worktree root or supply --tags FILE")
    return None


def check_tag(where, tag, tags, report, *, required=True):
    if tags is not None and tag in tags:
        report.add("OK", where, f"{tag} present in local evidence")
    elif not required:
        report.add("INFO", where, f"{tag} optional for draft")
    elif tags is None:
        report.add("UNKNOWN", where, f"verify {tag} with --tags FILE or --git")
    else:
        report.add("FAIL", where, f"{tag} absent from local evidence, check tag list or reference")


PIN = re.compile(
    r"(?<![\w-])(?:pip3? +install +(?P<pip>[\w.-]+)==|npm +(?:i|install) +"
    r"(?P<npm>(?:@[\w.-]+/)?[\w.-]+)@)(?P<value>[0-9][\w.+-]*)(?=$|[\s\x60'\"])"
)
LINK = re.compile(
    r"https://github\.com/([^/\s]+/[^/\s]+)/releases/(?:tag|download)/"
    r"([^/\s?#)>\x60'\"]+)"
)


def package_key(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def check_readme(args, names, tags, report):
    text = read(args.root / "README.md", report)
    if text is None:
        return
    expected = args.readme_version or args.target
    count = 0
    for n, line in enumerate(text.splitlines(), 1):
        where = f"README.md:{n}"
        for pin in PIN.finditer(line):
            tool = "pip" if pin["pip"] else "npm"
            if tool not in names:
                continue
            if not names[tool]:
                report.add("UNKNOWN", where, f"set the project name to identify {tool} pins")
                continue
            if tool == "pip":
                matches = package_key(pin["pip"]) == package_key(names[tool])
            else:
                matches = pin["npm"] == names[tool]
            if matches:
                count += 1
                report.compare(where, f"{tool} pin", pin["value"], expected)
        for link in LINK.finditer(line):
            if not args.repo:
                report.add("UNKNOWN", where, "supply --repo OWNER/NAME to scope release links")
            elif link[1].lower() == args.repo.lower():
                count += 1
                tag = unquote(link[2])
                if tag != "v" + expected:
                    report.compare(where, "release tag", tag, "v" + expected)
                if tag.startswith("v") and SEMVER.fullmatch(tag[1:]):
                    check_tag(where, tag, tags, report)
    if not count:
        report.add("INFO", "README.md", "no matching pins or release links")


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("target", type=version, help="exact X.Y.Z, optionally with prerelease/build")
    parser.add_argument("root", nargs="?", type=Path, default=Path("."), help="project root")
    parser.add_argument("--expect", choices=("draft", "published"), default="draft",
                        help="require target tag for published (default: draft)")
    parser.add_argument("--readme-version", type=version, help="intentional alternate README pin")
    parser.add_argument("--repo", help="GitHub OWNER/NAME for README release links")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--tags", type=Path, help="local UTF-8 tag snapshot")
    source.add_argument("--git", action="store_true", help="read local tags at the project root")
    args = parser.parse_args()
    if args.repo is not None and not re.fullmatch(r"[\w.-]+/[\w.-]+", args.repo):
        parser.error("--repo requires OWNER/NAME")
    if not args.root.is_dir():
        parser.error("provide a project directory")

    report = Report()
    print(f"Target {args.target} ({args.expect}) | publication unverified")
    names = manifests(args.root, args.target, report)
    check_changelog(args.root, args.target, report)
    tags = get_tags(args, report)
    source_name = "git" if args.git else "snapshot" if args.tags else "tag"
    check_tag(source_name, "v" + args.target, tags, report, required=args.expect == "published")
    check_readme(args, names, tags, report)
    return int(report.failed)


if __name__ == "__main__":
    raise SystemExit(main())
