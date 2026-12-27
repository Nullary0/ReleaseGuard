"""Read-only checks for a single, explicit release version."""

import argparse
import json
import math
import os
from pathlib import Path
import re
import subprocess
import tomllib
from urllib.parse import unquote

VERSION = "0.3.1"
MAX_FILE_BYTES = 1024 * 1024
NUMBER = r"(?:0|[1-9][0-9]*)"
IDENT = r"[A-Za-z0-9-]+"
SEMVER = re.compile(
    rf"{NUMBER}\.{NUMBER}\.{NUMBER}"
    rf"(?:-(?P<pre>{IDENT}(?:\.{IDENT})*))?"
    rf"(?:\+{IDENT}(?:\.{IDENT})*)?"
)


def is_version(value):
    match = SEMVER.fullmatch(value)
    if not match:
        return False
    parts = (match["pre"] or "").split(".")
    return not any(p.isdigit() and len(p) > 1 and p.startswith("0") for p in parts)


def version(value):
    if is_version(value):
        return value
    raise argparse.ArgumentTypeError("use exact SemVer, e.g. 1.2.3 or 1.2.3-rc.1")


class Report:
    def __init__(self):
        self.findings = []

    def add(self, status, location, message, *, check="evidence"):
        self.findings.append(dict(status=status, location=location, check=check, message=message))

    def compare(self, location, field, actual, expected):
        prefix = "v" if expected.startswith("v") else ""
        if actual == expected:
            self.add("OK", location, f"{field} {expected}", check=field)
        elif isinstance(actual, str) and actual.startswith(prefix) and is_version(actual[len(prefix):]):
            self.add("FAIL", location, f"{field} expected {expected}, found {actual}", check=field)
        else:
            self.add("INVALID", location, f"{field} expected {expected}, found invalid version", check=field)

    def finish(self, args, tag_source, tags):
        statuses = {finding["status"] for finding in self.findings}
        code = int(bool(statuses & {"FAIL", "UNKNOWN", "INVALID"}))
        if args.json:
            print(json.dumps({
                "schema_version": 1,
                "tool_version": VERSION,
                "target": args.target,
                "expectation": args.expect,
                "readme_version": args.readme_version or args.target,
                "publication": "unverified",
                "tag_evidence": {"source": tag_source, "available": tags is not None},
                "exit_code": code,
                "findings": self.findings,
            }, indent=2, allow_nan=False))
        else:
            print(f"Target {args.target} ({args.expect}) | publication unverified")
            for finding in self.findings:
                print("{status} {location} - {message}".format(**finding))
        return code


def read(path, report):
    try:
        if not path.is_symlink() and path.is_file():
            with path.open("rb") as stream:
                data = stream.read(MAX_FILE_BYTES + 1)
            if len(data) > MAX_FILE_BYTES:
                report.add("UNKNOWN", path.name, "file exceeds 1 MiB audit limit")
            else:
                return data.decode("utf-8-sig")
            return None
    except UnicodeError:
        report.add("INVALID", path.name, "file must be UTF-8")
        return None
    except OSError:
        pass
    report.add("UNKNOWN", path.name, "provide a readable regular UTF-8 file")
    return None


def finite_json_number(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("nonfinite JSON number")
    return number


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
                data = json.loads(text, object_pairs_hook=unique_keys,
                                  parse_constant=finite_json_number, parse_float=finite_json_number)
        except (ValueError, RecursionError) as error:
            line = getattr(error, "lineno", None)
            where = f"{filename}:{line}" if line else filename
            report.add("INVALID", where, "fix malformed manifest, duplicate keys or nonfinite numbers")
            continue
        if not isinstance(data, dict):
            status = "UNKNOWN" if python and data is None else "INVALID"
            report.add(status, filename, f"provide a table or object with a static {field}")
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
        heading = re.fullmatch(r" {0,3}##(?:[ \t]+(.*))?", line)
        if not heading:
            continue
        title = (heading[1] or "").split(maxsplit=1)
        token = title[0] if title else ""
        if token.startswith("[") and token.endswith("]"):
            token = token[1:-1]
        if token.lower() == "unreleased":
            continue
        where = f"CHANGELOG.md:{n}"
        actual = token.removeprefix("v")
        if not is_version(actual):
            report.add("INVALID", where, f"start the first release heading with {target} or [{target}]",
                       check="first release")
        else:
            report.compare(where, "first release", actual, target)
        return
    report.add("UNKNOWN", "CHANGELOG.md", f"add a ## [{target}] heading")


def valid_tag_name(tag):
    if tag in {"@", "HEAD"} or tag.startswith("refs/") or tag.endswith("."):
        return False
    if ".." in tag or "@{" in tag or re.search(r"[\x00-\x20\x7f~^:?*\[\\]", tag):
        return False
    return all(part and not part.startswith(".") and not part.endswith(".lock")
               for part in tag.split("/"))


def get_tags(args, report):
    if args.tags is not None:
        text = read(args.tags, report)
        if text is None:
            return None
        tags = {line for line in text.replace("\r\n", "\n").split("\n") if line}
        if any(not valid_tag_name(tag) for tag in tags):
            report.add("INVALID", "snapshot", "supply one short tag name per line")
            return None
        return tags
    if not args.git:
        return None
    if (args.root / ".git").exists():
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_ALLOW_PROTOCOL="", GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0")
        try:
            command = ["git", "-C", str(args.root)]
            options = dict(stderr=subprocess.DEVNULL, env=env, timeout=10)
            root = subprocess.check_output(
                command + ["rev-parse", "--is-inside-work-tree", "--show-prefix"], **options
            )
            if root.splitlines() == [b"true", b""]:
                result = subprocess.check_output(
                    command + ["for-each-ref", "--format=%(refname:strip=2)", "refs/tags/"], **options
                )
                # Split the Git stream before decoding: Unicode separators can be part of a ref.
                return {line.decode("utf-8") for line in result.splitlines()}
        except (OSError, UnicodeError, subprocess.SubprocessError):
            pass
    report.add("UNKNOWN", "git", "run at a Git worktree root or supply --tags FILE")
    return None


def check_tag(where, tag, tags, report, *, required=True):
    if tags is not None and tag in tags:
        report.add("OK", where, f"{tag} present in local evidence", check="local_tag")
    elif not required:
        report.add("INFO", where, f"{tag} optional for draft", check="local_tag")
    elif tags is None:
        report.add("UNKNOWN", where, f"verify {tag} with --tags FILE or --git", check="local_tag")
    else:
        report.add("FAIL", where, f"{tag} absent from local evidence, check tag list or reference", check="local_tag")


PIN = re.compile(
    r"(?<![\w-])(?:pip3? +install +(?P<pip>[\w.-]+)==|npm +(?:i|install) +"
    r"(?P<npm>(?:@[\w.-]+/)?[\w.-]+)@)(?P<value>[0-9][\w.+-]*)(?=$|[\s\x60'\"])"
)
LINK = re.compile(
    r"https://github\.com/(?P<repo>[\w.-]+/[\w.-]+)/releases/(?P<kind>tag|download)"
    r"(?P<path>/[^ \t\r\n?#)>\x60'\"]*)?(?=$|[\s?#)>\x60'\"])"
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
            elif link["repo"].lower() == args.repo.lower():
                count += 1
                path = (link["path"] or "").removeprefix("/")
                raw_tag, slash, asset = path.partition("/")
                tag = unquote(raw_tag)
                valid_path = (not slash if link["kind"] == "tag" else bool(asset) and "/" not in asset)
                if not valid_path or not tag.startswith("v") or not is_version(tag[1:]):
                    report.add("INVALID", where, "use a GitHub release URL with a v-prefixed SemVer tag",
                               check="release tag")
                    continue
                if tag != "v" + expected:
                    report.compare(where, "release tag", tag, "v" + expected)
                check_tag(where, tag, tags, report)
    if not count:
        report.add("INFO", "README.md", "no matching pins or release links")


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--version", action="version", version=f"ReleaseGuard {VERSION}")
    parser.add_argument("--json", action="store_true", help="emit a structured audit report")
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
    names = manifests(args.root, args.target, report)
    check_changelog(args.root, args.target, report)
    tags = get_tags(args, report)
    source_name = "git" if args.git else "snapshot" if args.tags else "tag"
    check_tag(source_name, "v" + args.target, tags, report, required=args.expect == "published")
    check_readme(args, names, tags, report)
    return report.finish(args, source_name, tags)


if __name__ == "__main__":
    raise SystemExit(main())
