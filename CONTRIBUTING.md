# Contributing

Start with a small example that reproduces the problem. Use made-up package names and a short local tag list. For vulnerabilities, see [security reporting](SECURITY.md).

Use Python 3.11 or newer and Git. From the repository root, run

```sh
python tests/test_cli.py -v
python releaseguard.py 0.5.1
```

The test script runs the CLI in subprocesses and uses temporary directories for Git tests. It fails on skipped tests or an empty suite.

Open pull requests against `dev`. Include the command, the observed result and a test for the expected behavior. Keep the tool offline and read-only. Update the README when a rule changes.

Maintainers use `beta` for reviewed candidates and `main` for stable work. A branch name or local tag alone does not confirm publication.

Please follow the [code of conduct](CODE_OF_CONDUCT.md).

The wheel check builds locally and installs the wheel into a temporary virtual environment. Install the pinned build backend listed in the project metadata, then run

```sh
python tests/check_wheel.py
```
