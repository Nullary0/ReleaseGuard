"""Build a wheel with the pinned backend and check its installed command."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def check_wheel(directory):
    wheel_dir = directory / "wheel"
    build_python = [sys.executable, "-m", "pip", "--disable-pip-version-check"]
    subprocess.run(
        [*build_python, "wheel", "--no-deps", "--no-index", "--no-build-isolation",
         "--wheel-dir", wheel_dir, ROOT],
        cwd=directory, check=True, timeout=90,
    )
    wheel, = wheel_dir.glob("releaseguard-*.whl")
    venv = directory / "venv"
    subprocess.run([sys.executable, "-m", "venv", venv], cwd=directory, check=True, timeout=90)

    windows = os.name == "nt"
    bin_dir = venv / ("Scripts" if windows else "bin")
    python = bin_dir / ("python.exe" if windows else "python")
    launcher = bin_dir / ("releaseguard.exe" if windows else "releaseguard")
    subprocess.run(
        [python, "-m", "pip", "--disable-pip-version-check", "install", "--no-deps", "--no-index", wheel],
        cwd=directory, check=True, timeout=90,
    )

    env = {key: value for key, value in os.environ.items() if key not in {"PYTHONHOME", "PYTHONPATH"}}
    subprocess.run([python, "-m", "pip", "check"], cwd=directory, env=env, check=True, timeout=30)
    fixtures = shutil.copytree(ROOT / "tests/fixtures", directory / "project fixtures")
    ready, drift = fixtures / "ready", fixtures / "drift"
    scope = ("--repo", "sample/boat", "--expect", "published")
    passing = ("1.2.3", ready, *scope, "--tags", ready / "tags.txt")
    failing = ("1.2.3", drift, *scope, "--tags", drift / "tags.txt")
    evidence = (*passing, "--commit", "1" * 40)
    fenced = shutil.copytree(ready, directory / "fenced project")
    shutil.copyfile(fixtures / "fence-changelog.md", fenced / "CHANGELOG.md")
    source = directory / "wheel source"
    source.mkdir()
    for filename in ("pyproject.toml", "README.md", "CHANGELOG.md"):
        shutil.copyfile(ROOT / filename, source / filename)
    version = wheel.name.split("-")[1]
    major, minor, patch = version.split(".")
    newer_version = f"{major}.{minor}.{int(patch) + 1}"
    newer = shutil.copytree(source, directory / "newer source")
    for filename in ("pyproject.toml", "CHANGELOG.md"):
        manifest = newer / filename
        manifest.write_text(manifest.read_text(encoding="utf-8").replace(version, newer_version, 1),
                            encoding="utf-8")

    bad_opener = shutil.copytree(ready, directory / "invalid opener")
    shutil.copyfile(fixtures / "invalid-backtick-opener.md", bad_opener / "CHANGELOG.md")
    cases = [
        ("invalid backtick opener",
         ("1.2.3", bad_opener, *scope, "--tags", bad_opener / "tags.txt"), 1),
        ("built wheel matches", (version, source, "--wheel", wheel), 0),
        ("stale built wheel", ("--json", newer_version, newer, "--wheel", wheel), 1),
        ("four-space fence", ("1.2.3", fenced, *scope, "--tags", fenced / "tags.txt"), 1),
        ("version", ("--version",), 0),
        ("text pass", passing, 0),
        ("JSON pass", ("--json", *passing), 0),
        ("text drift", failing, 1),
        ("JSON drift", ("--json", *failing), 1),
        ("usage error", ("--json", "v1.2.3"), 2),
        ("lightweight export", (*evidence, "--release-evidence", ready / "release-lightweight.json"), 0),
        ("annotated export", ("--json", *evidence, "--release-evidence", ready / "release-annotated.json"), 0),
        ("missing export", ("--json", *evidence, "--release-evidence", ready / "absent.json"), 1),
    ]
    for name, args, expected in cases:
        direct, installed = [
            subprocess.run(
                [*command, *args], cwd=directory, env=env, text=True, capture_output=True, timeout=20,
            )
            for command in ([sys.executable, ROOT / "releaseguard.py"], [launcher])
        ]
        if (
            direct.returncode != expected or installed.returncode != expected
            or direct.stdout != installed.stdout
            or direct.stderr.replace("releaseguard.py", "releaseguard").split()
            != installed.stderr.replace("releaseguard.exe", "releaseguard").split()
        ):
            raise AssertionError(f"{name}: exit/output differs\n{direct}\n{installed}")
        if name == "stale built wheel":
            expected_message = f"wheel METADATA Version expected {newer_version}, found {version}"
            if expected_message not in installed.stdout:
                raise AssertionError(installed.stdout)
        print(f"PASS {name} (exit {expected})")
    print(f"Installed wheel matched the direct script in {len(cases)} cases.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="releaseguard-wheel-") as temp:
        check_wheel(Path(temp))
