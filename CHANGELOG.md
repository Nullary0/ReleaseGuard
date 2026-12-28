# Changes

## Unreleased

- Check multiple local wheels in one audit by repeating the wheel option. Report each result in input order.

## [0.6.0] - Development checkpoint

- Add an optional offline wheel metadata check for stale or contradictory release artifacts.

## [0.5.1] - Development checkpoint

- Keep headings inside changelog code examples hidden when a closing fence is indented by four or more spaces.

## [0.5.0] - Development checkpoint

- Add a local wheel with a releaseguard console command. The direct Python script remains available.
- Check installed command behavior in a clean environment, including the offline release export examples.

## [0.4.0] - Development checkpoint

- Check an optional GitHub release export offline against the expected repository, tag and commit.
- Resolve lightweight and annotated tags from the supplied records and report agreement as captured.

## [0.3.1] - Development checkpoint

- Require Git to confirm the project's worktree root before reading tags.
- Preserve exact Git tag names containing Unicode line separators.

## [0.3.0] - Development checkpoint

- Flag malformed first release headings and same-repository GitHub release URLs as invalid.
- Keep valid version mismatches distinct from malformed evidence.

## [0.2.0] - Development checkpoint

- Add a deterministic JSON audit report and a version command.
- Distinguish invalid input, missing evidence and confirmed mismatches while preserving exit codes.
- Limit input file reads and reject malformed snapshots and nonfinite JSON numbers.

## [0.1.0] - Development prototype

- Check an explicit release version against static Python and Node manifests and the first release heading.
- Show stale installation pins and missing GitHub release tags with README line numbers.
- Distinguish a draft from a published expectation using local evidence. Allow an intentional stable README version during a prerelease.
