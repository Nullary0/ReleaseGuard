# ReleaseGuard

Check the version you plan to ship against the files in a Python or Node project. If both manifests exist, ReleaseGuard checks both. It runs offline and leaves your files and tags alone.

## Try it

Use Python 3.11 or newer. Download the [dev branch](https://github.com/Nullary0/ReleaseGuard/tree/dev) and open a terminal in the folder containing `releaseguard.py`. Use `python3` or `py -3` in place of `python` if needed.

```sh
python releaseguard.py 0.6.0
```

This checks ReleaseGuard's own draft. You should see `OK` for the manifest and changelog. The draft can pass before a tag exists.

Now try the sample project with an outdated version.

```sh
python releaseguard.py 1.2.3 tests/fixtures/drift --repo sample/boat --expect published --tags tests/fixtures/drift/tags.txt
```

Two lines from the report show where to look.

```text
FAIL package.json:3 - version expected 1.2.3, found 1.2.2
FAIL README.md:3 - v1.2.4 absent from local evidence, check tag list or reference
```

This example exits with code 1 on purpose. Open the sample's [manifest](tests/fixtures/drift/package.json) and [README](tests/fixtures/drift/README.md) to compare them.

## Install the command from a local wheel

The script above is ready to use from a checkout. If you prefer a `releaseguard` command on your path, activate a Python 3.11 or newer virtual environment and run these commands from the checkout.

```sh
python -m pip wheel --no-deps --wheel-dir dist .
python -m pip install --no-index --no-deps dist/releaseguard-0.6.0-py3-none-any.whl
releaseguard --version
```

Building may download the pinned setuptools backend. If that version is already installed in the build environment, add `--no-index --no-build-isolation` to build offline. Installing a built wheel and running the audit require no network access or runtime dependencies. From the project you want to check, run `releaseguard 2.4.0` with your target version. The command accepts the same arguments as `python releaseguard.py`.

## Check your project

Pass the exact version, then the path to your project's root. Omit the path to check the current directory.

```sh
python releaseguard.py 2.4.0 ../my-project
python releaseguard.py 2.4.0 ../my-project --repo owner/my-project --expect published --git
```

| Option | What it changes |
| --- | --- |
| `--expect draft` | Default. The target tag is optional. |
| `--expect published` | Require the exact tag `v2.4.0` for target `2.4.0` in a local tag source. This does not confirm publication. |
| `--git` | Read exact local tag names at the project's verified Git worktree root. Requires Git. |
| `--tags FILE` | Read a UTF-8 snapshot with one short tag name per line, such as `v2.4.0`. The path is relative to the working directory. Use this or `--git`. |
| `--repo OWNER/NAME` | Scope README release links and identify the expected repository in an optional release export. Does not verify the identity of the local checkout. |
| `--readme-version VERSION` | Set a different expected version for README pins and links. |
| `--release-evidence FILE` | Also check a saved GitHub release export. Requires `--expect published`, `--repo` and `--commit`. |
| `--commit SHA` | Compare an independently chosen full lowercase commit SHA against the export; requires `--release-evidence`. |

A local tag can be stale or missing from a shallow clone. The local tag check compares names only; the optional export check compares supplied commit records as captured. Neither proves current publication on GitHub, PyPI or npm. ReleaseGuard never fetches tags, changes versions or creates a release.

### Keep the stable install command during a prerelease

The preview fixture targets `1.3.0-rc.1+build.007` while the README still recommends `1.2.3`. Declare that choice explicitly.

```sh
python releaseguard.py 1.3.0-rc.1+build.007 tests/fixtures/preview --readme-version 1.2.3 --repo sample/boat --tags tests/fixtures/preview/tags.txt
```

This passes. Remove `--readme-version 1.2.3` and the old pin fails. A prerelease can also use `--expect published` once you expect its own tag to exist.

## What counts as evidence

- Use [SemVer 2.0.0](https://semver.org/spec/v2.0.0.html) without a leading `v` for the target. Case, prerelease order and build metadata must match exactly. ReleaseGuard compares strings and does not translate Python version conventions.
- Provide a static `[project].version` in [pyproject.toml](https://packaging.python.org/en/latest/specifications/pyproject-toml/) or a top-level `version` in [package.json](https://docs.npmjs.com/cli/v11/configuring-npm/package-json/). A dynamic Python version is unknown.
- The first level-two heading in `CHANGELOG.md` after any `Unreleased` headings must begin with the version. Examples include `## [2.4.0] - 2026-03-01` and `## v2.4.0`. Fenced examples are skipped.
- `README.md` must exist. The line scanner looks for a project package as the first argument of `pip install name==X.Y.Z`, `pip3 install name==X.Y.Z`, `npm install name@X.Y.Z` or `npm i name@X.Y.Z`. It includes code examples and scoped npm names. Unrelated packages and unpinned commands can stay unchanged.
- For GitHub URLs containing `/releases/tag/` or `/releases/download/`, supply `--repo`. Links for other projects are ignored. Every matching link needs a tag in local evidence, even during a draft. The scanner treats all such links as current, including links in historical notes.

The scanner doesn't parse shell syntax, flags before package names, split commands, other package managers or arbitrary Markdown. A README without recognized references gets an informational line. Each input must be a regular UTF-8 file at most 1 MiB in size. A manifest line number appears only when the version key is unambiguous.

## Check a supplied GitHub release export

Use this check when you have a GitHub release record and want to compare its tag with an independently chosen commit. The example uses synthetic records included in this repository.

```sh
python releaseguard.py 1.2.3 tests/fixtures/ready --repo sample/boat --expect published --tags tests/fixtures/ready/tags.txt --release-evidence tests/fixtures/ready/release-annotated.json --commit 1111111111111111111111111111111111111111 --json
```

The export check runs in addition to the normal local tag checks. Supply `--tags` or `--git` for those checks. The expected tag is `v` followed by the exact target version. Pass a full 40-character lowercase commit SHA from the commit you intend to audit. ReleaseGuard compares the supplied SHA to the export, not to the local Git HEAD or the contents of the audited files.

Save a UTF-8 JSON object like the [lightweight example](tests/fixtures/ready/release-lightweight.json). Collect the GitHub.com records separately.

| Field | Required data |
| --- | --- |
| `schema_version` | Integer `1`. |
| `repository` | GitHub.com `OWNER/REPO` from the source of the records. |
| `captured_at` | Capture time in UTC, such as `2026-03-02T13:30:00Z`. |
| `release` | `tag_name`, Boolean `draft` and `prerelease`, and `published_at`. A non-draft release needs a UTC publication timestamp no later than capture. |
| `ref` | The exact GitHub ref record with `ref` and `object`. The object has a `type` and full lowercase `sha`. |
| `tag_objects` | An empty array for a lightweight tag. For an annotated tag, include each tag object's own `sha` and its target `object`, in traversal order, up to eight records. The final target must be a commit. |

A non-draft prerelease can match a published expectation. In the report, `release_evidence` is `OK` when the records match as captured, `FAIL` when they contradict the expectation, or `UNKNOWN` when evidence is missing or invalid. Both failure and unknown exit with code 1. The top-level publication status stays `unverified`. The export may be stale and ReleaseGuard cannot authenticate it. A release's `target_commitish` plays no role in the comparison.

## Check a local wheel before release

Pass the built wheel you intend to ship. From this checkout, check a locally built ReleaseGuard wheel with

```sh
python releaseguard.py 0.6.0 --wheel dist/releaseguard-0.6.0-py3-none-any.whl
```

The check compares the wheel filename and top-level `.dist-info/METADATA` against the exact release target. It also compares the distribution name with the Python manifest when present. A stale wheel can fail while the source files pass.

Repeat the option to check a batch, for example when you built wheels for several platforms.

```sh
python releaseguard.py 2.4.0 --wheel dist/sample-2.4.0-cp311-cp311-win_amd64.whl --wheel dist/sample-2.4.0-cp311-cp311-manylinux_2_28_x86_64.whl
```

The audit lists each wheel in command-line order. A missing, invalid or mismatching wheel fails the batch, and later files are still checked.

The audit reads one metadata member. It supports stored or deflated data, wheels up to 16 MiB and 4,096 members, and metadata up to 256 KiB. A Python version that needs PEP 440 normalization, such as `1.2.3rc1`, yields `UNKNOWN`. The check cannot verify the wheel's payload or publication. It reads the metadata without extracting files, installing the wheel or running build code. See the [wheel format](https://packaging.python.org/en/latest/specifications/binary-distribution-format/) and [Core Metadata specification](https://packaging.python.org/en/latest/specifications/core-metadata/).

## Output and exit codes

| Finding | Meaning |
| --- | --- |
| `FAIL` | A supported value disagrees with the target or a tag is absent from the supplied local list. |
| `INVALID` | A required value or file has an invalid format. |
| `UNKNOWN` | The evidence is missing, unreadable or unsupported. |
| `OK` | The check passed using the supplied evidence. |
| `INFO` | An optional check or a note about the scan. |

Exit code **0** means all required checks passed using the supplied evidence; publication remains unverified. **1** means the report contains a `FAIL`, `INVALID` or `UNKNOWN`. **2** means the command needs correction.

```sh
python releaseguard.py --version
python releaseguard.py --json 1.2.3 tests/fixtures/ready --repo sample/boat --expect published --tags tests/fixtures/ready/tags.txt
```

With `--json`, a completed audit writes one JSON object to stdout. Schema version 1 includes the target, expectation, effective README version, tool version, publication, tag evidence, exit code and ordered findings. Each finding has a `status`, `location`, `check` and `message`. Command usage errors still go to stderr and produce no report.

The `publication` value is always `unverified`. Use `tag_evidence.available` to distinguish a usable local list, which can be empty, from missing or invalid evidence. Findings with `check: "local_tag"` describe membership in that list.

## Project

For the 0.6.0 development checkpoint, Ubuntu and Windows each passed 36 CLI tests and 12 checks of the installed command. macOS remains unverified. [CI results](https://github.com/Nullary0/ReleaseGuard/actions/runs/52073742510)

The 0.6.0 prototype is on `dev`. See [changes](CHANGELOG.md), [plans](ROADMAP.md), [contributing](CONTRIBUTING.md), [conduct](CODE_OF_CONDUCT.md), [security](SECURITY.md) and the [MIT license](LICENSE).
