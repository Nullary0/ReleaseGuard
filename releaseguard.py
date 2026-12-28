"""Read-only checks for a single, explicit release version."""

import argparse
from datetime import datetime
from email.parser import HeaderParser
import json
import math
import os
from pathlib import Path
import re
import stat
import subprocess
import tomllib
from urllib.parse import unquote
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile
from zlib import error as ZlibError

VERSION = "0.6.0"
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


def load_json(text):
    return json.loads(text, object_pairs_hook=unique_keys,
                      parse_constant=finite_json_number, parse_float=finite_json_number)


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
                data = load_json(text)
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
            if re.fullmatch(rf" {{0,3}}{fence}[ \t]*", line):
                fence = None
            continue
        marker = re.match(r"^ {0,3}(\x60{3,}|~{3,})", line)
        if marker:
            # Backtick fences cannot have backticks in the info string.
            if marker[1].startswith("\x60") and "\x60" in line[marker.end():]:
                continue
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


COMMIT_SHA = re.compile(r"[0-9a-f]{40}")
REPOSITORY = re.compile(r"[\w.-]+/[\w.-]+")
UTC_TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z")
MAX_TAG_OBJECTS = 8


def utc_time(value):
    if not isinstance(value, str) or not UTC_TIME.fullmatch(value):
        raise ValueError("use a UTC timestamp ending in Z")
    return datetime.fromisoformat(value)


def peel_exported_ref(ref, objects):
    if not isinstance(objects, list) or len(objects) > MAX_TAG_OBJECTS:
        raise ValueError("supply up to eight ordered annotated tag objects")
    pointer = ref["object"]
    seen = set()
    for obj in objects:
        if pointer["type"] != "tag":
            raise ValueError("unexpected object after tag resolution")
        sha = pointer["sha"]
        if not COMMIT_SHA.fullmatch(sha) or sha in seen or obj["sha"] != sha:
            raise ValueError("annotated tag chain has a broken or repeated object ID")
        seen.add(sha)
        pointer = obj["object"]
    if pointer["type"] != "commit" or not COMMIT_SHA.fullmatch(pointer["sha"]):
        raise ValueError("tag chain must resolve to a full commit SHA")
    return pointer["sha"]


def match_release_export(data, args):
    tag = "v" + args.target
    if type(data["schema_version"]) is not int or data["schema_version"] != 1:
        raise ValueError("unsupported release evidence schema")
    repo = data["repository"]
    if not REPOSITORY.fullmatch(repo):
        raise ValueError("invalid repository in export")
    if repo.lower() != args.repo.lower():
        return "FAIL", "export repository differs from --repo"

    captured = data["captured_at"]
    capture_time = utc_time(captured)
    release = data["release"]
    if not isinstance(release["tag_name"], str) or not valid_tag_name(release["tag_name"]):
        raise ValueError("invalid release tag in export")
    if release["tag_name"] != tag:
        return "FAIL", f"release record does not name {tag}"
    if type(release["draft"]) is not bool or type(release["prerelease"]) is not bool:
        raise ValueError("draft and prerelease must be booleans")
    if release["draft"]:
        return "FAIL", "export describes a draft release"
    if utc_time(release["published_at"]) > capture_time:
        raise ValueError("publication timestamp follows capture timestamp")

    ref = data["ref"]
    name = ref["ref"]
    if not isinstance(name, str) or not name.startswith("refs/tags/") or not valid_tag_name(name[10:]):
        raise ValueError("supply an exact refs/tags/<tag> record")
    if name != "refs/tags/" + tag:
        return "FAIL", f"ref record does not name refs/tags/{tag}"
    commit = peel_exported_ref(ref, data["tag_objects"])
    if commit != args.commit:
        return "FAIL", f"exported {tag} resolves to {commit}, expected {args.commit}"
    state = "prerelease" if release["prerelease"] else "release"
    return "OK", f"{state} matched as captured at {captured} for {tag} and {commit}"


def check_release_export(args, report):
    text = read(args.release_evidence, report)
    status, message = "UNKNOWN", "release export unavailable"
    if text is not None:
        try:
            status, message = match_release_export(load_json(text), args)
        except (KeyError, TypeError, ValueError, RecursionError):
            message = "release export is invalid or incomplete; supply schema version 1 and a complete tag chain"
    report.add(status, "release export", message, check="release_evidence")


MAX_WHEEL_BYTES = 16 * 1024 * 1024
MAX_WHEEL_METADATA = 256 * 1024
CORE_METADATA = {"1.0", "1.1", "1.2", "2.1", "2.2", "2.3", "2.4", "2.5", "2.6"}
PACKAGE_NAME = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?")


def safe_wheel_member(name):
    return (
        "\\" not in name and ":" not in name
        and not any(ord(char) < 32 or ord(char) == 127 for char in name)
        and all(part not in {"", ".", ".."} for part in name.removesuffix("/").split("/"))
    )


def read_wheel_headers(path):
    if path.is_symlink() or not path.is_file():
        raise OSError("wheel must be a regular file")
    with path.open("rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise OSError("wheel must be a regular file")
        if info.st_size > MAX_WHEEL_BYTES:
            return None, "wheel exceeds 16 MiB audit limit"
        with ZipFile(stream) as archive:
            members = archive.infolist()
            if len(members) > 4096:
                return None, "wheel exceeds 4096 members"
            if any(not safe_wheel_member(member.orig_filename) for member in members):
                raise ValueError("unsafe wheel member path")
            candidates = [member for member in members if member.filename.endswith(".dist-info/METADATA")]
            if not candidates:
                return None, "wheel has no .dist-info/METADATA"
            if len(candidates) != 1 or candidates[0].filename.count("/") != 1:
                raise ValueError("expected one top-level .dist-info/METADATA")
            metadata = candidates[0]
            mode = (metadata.external_attr >> 16) if metadata.create_system == 3 else 0
            if stat.S_IFMT(mode) not in {0, stat.S_IFREG} or metadata.flag_bits & 1:
                raise ValueError("wheel METADATA must be a regular, unencrypted member")
            if metadata.compress_type not in {ZIP_STORED, ZIP_DEFLATED}:
                return None, "wheel METADATA compression is unsupported"
            if max(metadata.file_size, metadata.compress_size) > MAX_WHEEL_METADATA:
                return None, "wheel METADATA exceeds 256 KiB audit limit"
            with archive.open(metadata) as entry:
                content = entry.read(MAX_WHEEL_METADATA + 1)
            if len(content) > MAX_WHEEL_METADATA:
                return None, "wheel METADATA exceeds 256 KiB audit limit"
            headers = HeaderParser().parsestr(content.decode("utf-8"))
            if headers.defects:
                raise ValueError("malformed wheel METADATA headers")
            return headers, metadata.filename.split("/")[0]


def audit_wheel(path, expected, project_name):
    if path.suffix != ".whl":
        return "INVALID", "supply a .whl file"
    parts = path.stem.split("-")
    if len(parts) not in {5, 6} or not PACKAGE_NAME.fullmatch(parts[0]):
        return "INVALID", "wheel filename must contain the distribution, version and compatibility tags"
    if any(not re.fullmatch(r"[A-Za-z0-9_.]+", part) for part in parts[2:]):
        return "INVALID", "invalid wheel filename tags"
    if len(parts) == 6 and parts[2][0] not in "0123456789":
        return "INVALID", "wheel build tag must start with a digit"
    try:
        headers, location = read_wheel_headers(path)
    except OSError:
        return "UNKNOWN", "provide a readable regular wheel file"
    except (BadZipFile, EOFError, RuntimeError, UnicodeError, ValueError, ZlibError):
        return "INVALID", "invalid wheel archive or METADATA"
    if headers is None:
        return "UNKNOWN", location

    fields = {}
    for key in ("Metadata-Version", "Name", "Version"):
        values = headers.get_all(key) or []
        if not values:
            return "UNKNOWN", f"wheel METADATA is missing {key}"
        if len(values) != 1 or not values[0] or any(ord(c) < 32 or ord(c) == 127 for c in values[0]):
            return "INVALID", f"invalid or duplicate wheel METADATA {key}"
        fields[key] = values[0]
    if fields["Metadata-Version"] not in CORE_METADATA:
        return "UNKNOWN", "unsupported wheel Core Metadata version"
    name, actual = fields["Name"], fields["Version"]
    if not PACKAGE_NAME.fullmatch(name):
        return "INVALID", "invalid wheel METADATA Name"
    if not is_version(actual) or not is_version(parts[1]):
        return "UNKNOWN", "wheel version requires normalization outside the exact SemVer audit"
    if package_key(name) != package_key(parts[0]) or actual != parts[1]:
        return "FAIL", "wheel filename disagrees with METADATA name or version"
    dist_info = location.removesuffix(".dist-info").rsplit("-", 1)
    if len(dist_info) != 2 or package_key(dist_info[0]) != package_key(name) or dist_info[1] != actual:
        return "FAIL", "wheel .dist-info directory disagrees with METADATA name or version"
    if project_name and package_key(name) != package_key(project_name):
        return "FAIL", "wheel METADATA Name differs from the Python project name"
    if actual != expected:
        return "FAIL", f"wheel METADATA Version expected {expected}, found {actual}"
    return "OK", f"wheel METADATA Version {expected}"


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
    parser.add_argument("--release-evidence", type=Path, help="require an offline GitHub release export")
    parser.add_argument("--wheel", type=Path, help="check the METADATA in a local Python wheel")
    parser.add_argument("--commit", help="expected full lowercase commit SHA for the release export")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--tags", type=Path, help="local UTF-8 tag snapshot")
    source.add_argument("--git", action="store_true", help="read local tags at the project root")
    args = parser.parse_args()
    if args.repo is not None and not REPOSITORY.fullmatch(args.repo):
        parser.error("--repo requires OWNER/NAME")
    if args.release_evidence is not None:
        if not args.repo or args.expect != "published" or not COMMIT_SHA.fullmatch(args.commit or ""):
            parser.error("--release-evidence requires --expect published, --repo and a full lowercase --commit SHA")
    elif args.commit is not None:
        parser.error("--commit requires --release-evidence")
    if not args.root.is_dir():
        parser.error("provide a project directory")

    report = Report()
    names = manifests(args.root, args.target, report)
    check_changelog(args.root, args.target, report)
    tags = get_tags(args, report)
    source_name = "git" if args.git else "snapshot" if args.tags else "tag"
    check_tag(source_name, "v" + args.target, tags, report, required=args.expect == "published")
    check_readme(args, names, tags, report)
    if args.release_evidence is not None:
        check_release_export(args, report)
    if args.wheel is not None:
        status, message = audit_wheel(args.wheel, args.target, names.get("pip"))
        report.add(status, "wheel", message, check="wheel_metadata")
    return report.finish(args, source_name, tags)


if __name__ == "__main__":
    raise SystemExit(main())
