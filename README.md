# ReleaseGuard

Check the version you plan to ship against the files in a Python or Node project. If both manifests exist, ReleaseGuard checks both. It runs offline and leaves your files and tags alone.

## Try it

Use Python 3.11 or newer. Download the [dev branch](https://github.com/Nullary0/ReleaseGuard/tree/dev) and open a terminal in the folder containing `releaseguard.py`. Use `python3` or `py -3` in place of `python` if needed.

```sh
python releaseguard.py 0.1.0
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

## Check your project

Pass the exact version, then the path to your project's root. Omit the path to check the current directory.

```sh
python releaseguard.py 2.4.0 ../my-project
python releaseguard.py 2.4.0 ../my-project --repo owner/my-project --expect published --git
```

| Option | What it changes |
| --- | --- |
| `--expect draft` | Default. The target tag is optional. |
| `--expect published` | Require the exact tag `v2.4.0` for target `2.4.0`. Supply a tag source below. |
| `--git` | Read local tag names at the project's Git worktree root. Requires Git. |
| `--tags FILE` | Read a UTF-8 snapshot with one short tag name per line, such as `v2.4.0`. The path is relative to the working directory. Use this or `--git`. |
| `--repo OWNER/NAME` | Identify which GitHub release links belong to this project. |
| `--readme-version VERSION` | Set a different expected version for README pins and links. |

A local tag can be stale or missing from a shallow clone. ReleaseGuard checks tag names only. It cannot tell which commit shipped or whether GitHub, PyPI or npm published anything. It never fetches tags, changes versions or creates a release.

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

The scanner doesn't parse shell syntax, flags before package names, split commands, other package managers or arbitrary Markdown. A README without recognized references gets an informational line. Files must be regular UTF-8 files. A manifest line number appears only when the version key is unambiguous.

Exit code **0** means the required local checks passed. **1** means a mismatch (`FAIL`) or missing evidence (`UNKNOWN`). **2** means the command needs correction. Run `python releaseguard.py --help` for syntax.

## Project

The 0.1.0 prototype is on `dev`. See [changes](CHANGELOG.md), [plans](ROADMAP.md), [contributing](CONTRIBUTING.md), [conduct](CODE_OF_CONDUCT.md), [security](SECURITY.md) and the [MIT license](LICENSE).
