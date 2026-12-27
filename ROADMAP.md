# Roadmap

ReleaseGuard audits an explicit target version against local evidence. A passing check says what agrees in the supplied files and tag list. GitHub and registry publication remain unverified. Version numbers below describe proposed checkpoints and carry no dates.

## Done

- [x] **0.1.0** checked static Python and Node manifest versions, the first release heading, recognized README pins and GitHub release links. Fixtures cover mismatches, missing tags and a prerelease that deliberately keeps the stable install pin. All 16 CLI tests passed locally and on Ubuntu and Windows. [Commit](https://github.com/Nullary0/ReleaseGuard/commit/c81afd68d9ed9d8bc71022da235c6e07899d5ce1) · [CI](https://github.com/Nullary0/ReleaseGuard/actions/runs/52057661934)
- [x] **0.2.0** added the version command and deterministic JSON output. Reports distinguish invalid input, missing evidence and mismatches while keeping exit codes 0, 1 and 2. Added bounded file reads and tests for stale links, invalid snapshots and nonfinite JSON. All 22 CLI tests and the documented draft command passed on Ubuntu and Windows. [Commit](https://github.com/Nullary0/ReleaseGuard/commit/0a653cf9bbffdf186267ac60e84212ecb875fd42) · [CI](https://github.com/Nullary0/ReleaseGuard/actions/runs/52058294463)

- [x] **0.3.0** added explicit validation of the first release heading and same-repository GitHub release URLs. Regression tests cover malformed headings and tags, older changelog entries, valid links and stable pins during a prerelease.

- [x] **0.3.1** fixed two local tag evidence false passes: discovery of enclosing repositories through an invalid Git marker, and Unicode line separators within a single tag. Added CLI regressions.

- [x] **0.4.0** added opt-in GitHub release evidence with an explicit expected commit, bound tag records, and offline checks for lightweight and annotated tags. Local and exported checks are reported separately.

## In development

- [ ] Review and validate the current checkpoint against the Ubuntu and Windows CI runs. Investigate changelog fences: a closing marker indented four spaces must stay inside the example; otherwise an example heading can hide an actual mismatching release heading.
- [ ] Verify macOS when a runner is available. The original job was still queued at the last check. The separate manual workflow may require registration on the default branch. Mark this complete when logs from a known commit show the full CLI suite and documented draft command passing on macOS.

## Planned

- [ ] **1. Next candidate — tighten literal rules and diagnostics.** Start with small examples of actual missed pins and false positives. Keep static manifest versions and the first release heading tied to the explicit target. Test a historical changelog entry that matches the target while the latest entry differs. If a README exception is needed, scope it to the intentional reference and keep another stale pin failing in the same fixture. Preserve exit codes and test that human and JSON reports agree on each finding. Check that unusual input stays printable and JSON remains parseable.
- [ ] **2. Later candidate — bind optional local evidence to a commit.** Specify which source, ref and commit each new input actually identifies. Start with a local annotated tag and a lightweight tag, and distinguish the tag object from the commit it names. A matching commit should pass, a different commit should produce a mismatch, and a name-only snapshot should leave the binding unknown. This depends on agreeing which commit the audit is meant to describe. Local agreement still leaves publication unverified.
- [ ] **3. Candidate after the evidence rules settle — publish a copyable audit example for CI.** Use an explicit target and a local snapshot or Git checkout. Verify the example with a passing draft, a stale README pin that fails the job, and a shallow checkout that lacks required evidence. Include the exact exit codes and a way to review the JSON output in the job log. The example should require no secrets.
- [ ] **4. Longer-term candidate — validate release exports from real collection workflows.** Pursue this only with a real, stable export format. An operator supplies the file offline and decides whether to trust its provenance. Test a correct repository, tag and commit, a contradictory record, and an incomplete record. Keep exported claims distinct from independent confirmation of publication. Commit-binding rules come first.
- [ ] **5. Longer-term candidate — compare supported package metadata.** Start with one real build or dry-run manifest already produced by the project's tooling. Test agreement, a conflicting version and missing metadata. Document which formats are supported and preserve the distinction between package metadata and a published artifact. ReleaseGuard should consume local output without running package hooks or build scripts.
- [ ] **6. Longer-term candidate — add an installed command.** Revisit once the CLI and JSON contract settle. Build and install from local artifacts in a clean environment. Check that the installed command and direct script have the same version, findings and exit codes for the documented passing and failing examples.

## Research / validation backlog

Keep a record of sources, representative fixtures, competitor comparison, a minimal proof of concept where needed, and a build/drop decision.

- [ ] **Real tag/version drift cases.** Collect small redacted reproductions from public projects and compare against npm/Python versioning and GitHub release docs. Prioritize recurring failures rather than rare syntaxes; add a fixture before adding a rule.
- [ ] **Published-release evidence.** Investigate explicit, read-only exported GitHub release/commit metadata and package registry metadata. Test missing tags, lightweight vs annotated tags, prereleases, and tag/commit mismatch. Only implement if evidence can be bound to the exact target without pretending local tags confirm publication.
- [ ] **README pins versus legitimate historical references.** Sample real installation instructions, stable vs preview examples, pip/uv/npm/pnpm/lockfile commands, and links to older release notes. Build a clearer opt-in scoped rule if it materially reduces false positives; otherwise document the intentionally narrow parser.
- [ ] **Package artifact preflight.** Compare existing tools such as publint, npm pack dry runs, Python wheels/sdists and release automation. Check whether a minimal, offline manifest comparison catches an uncovered problem without running packaging scripts or reading credentials. Do not duplicate mature packagers.
- [ ] **Monorepos and additional ecosystems.** Evaluate actual requests and examples before supporting Cargo, Go, Maven or workspaces. Require an explicit release target and a meaningful fixture per ecosystem; postpone broad generic parsers.
- [ ] **CI and report usefulness.** Trial the JSON/exit contract in a public synthetic release workflow. Determine whether concise Markdown or an installed command reduces setup friction; avoid a hosted service until real demand exists.

### Research findings — 27 Dec 2026: exported release evidence

**Decision: prototype an opt-in offline evidence contract only after local verification is stable.** A release record's `target_commitish` is not proof of the tagged commit; GitHub may ignore it when the tag already exists. The input should explicitly bind owner/repo, exact expected tag and full commit ID, capture timestamp, release state and the exact `refs/tags/<tag>` response. For annotated tags, resolve the typed object chain to a commit with a bounded traversal; verify every hop's identity. Report matched **as captured**, mismatch or unknown. A local tag or a bare `404` does not prove present-day remote publication. Keep the offline audit credential-free, with collection performed separately if the user chooses.

Acceptance fixtures: lightweight tag; annotated tag with distinct object/commit IDs; wrong peeled commit despite matching target_commitish; missing object/ref, prefix collision, draft versus published and explicitly published prerelease. Compare the user setup steps against `gh release view`; prefer a tiny manifest or documented collector over an integrated network client.

Sources: [GitHub releases API](https://docs.github.com/en/rest/releases/releases#get-a-release-by-tag-name), [Git refs](https://docs.github.com/en/rest/git/refs#get-a-reference), [annotated tag objects](https://docs.github.com/en/rest/git/tags#get-a-tag), [CLI release view](https://cli.github.com/manual/gh_release_view), [REST troubleshooting](https://docs.github.com/en/rest/using-the-rest-api/troubleshooting-the-rest-api).

## Deferred / out of scope

- [ ] Automatic version bumps, tag creation, publishing and deployment are outside the audit's scope.
- [ ] Live release or registry checks, credentials, network calls and broad shell or Markdown interpretation are deferred. Revisit parsing only when a concrete missed check justifies it.
