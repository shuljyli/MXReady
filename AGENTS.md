# Repository Guidelines

## Project Structure & Module Organization

MXReady statically assesses PyTorch CUDA extensions for migration to MetaX MXMACA.

- `src/mxready/`: FastAPI endpoints, domain models, scanning, reporting, and CLI entry points.
- `src/mxready/agent/`: optional BYOK code workspace (provider config, keyring/encrypted vault, model providers, read-only/elevated tools, approvals, audit); never imported by Web or the runner.
- `mcp/src/mxready_mcp/`: standalone stdio adapter. Keep `mxready.mcp.server` working. Local scanning requires an explicit host-selected trusted checkout. Never accept model-selected paths or publish workspace reports to the Web store.
- `skills/mxready-migration/`: optional migration guidance usable without MCP. Keep both downloads independent and test `scripts/build_components.py` outside the checkout.
- `src/mxready_runner/`: user-controlled hardware verification CLI.
- `frontend/src/`: React/TypeScript components, API client, styles, and colocated tests; builds to `frontend/dist/`.
- `src/mxready/resources/rules/v1/` and `src/mxready/resources/schemas/`: versioned YAML rules and verification-result schema.
- `tests/backend/`, `tests/runner/`, and `tests/fixtures/`: Python tests and minimal repository fixtures; `tests/load/` contains Locust scenarios.
- `src/mxready/persistence/`: SQLite storage, migrations, and task leases.
- `scripts/`: development/operations entry points and contract generation; production CLI modules live in `src/mxready/cli/`.
- `packaging/`: shared release installer and Windows/Unix launcher templates; generated wheel/sdist and platform ZIPs belong in ignored `dist/`.
- `tests/integration/`: sdist/wheel and installation-independent smoke tests.
- `frontend/src/hooks/`: scan lifecycle, URL restoration, cancellation, and bounded polling retries.
- `docs/` and `examples/`: architecture/reference documentation and pinned evidence.
- `docs/cli.md`: detailed CLI usage and local scan output naming. Keep both root guides (`README.md` in Chinese and `README.en.md` in English) aligned with changes to commands, downloads and supported features.
- `src/mxready/tui/`: optional Textual full-screen `mxready` / `python -m mxready` command workspace; launcher in `cli/terminal.py` must keep help/version usable without the `tui` extra.
- The TUI keeps scan and `/code` transcripts in separate sessions; `/scan` and `/code` switch without discarding either context. `mxready --code` and the standalone `mxready-agent` start in the code workspace.
- The agent workspace is read-only by default. `/elevate` only unlocks write/patch/command tools, and every such call still requires a per-call approval; `/restrict` revokes immediately. Never persist elevation.
- Provider credentials live in the OS keyring or the scrypt + AES-GCM vault; config files may store only `key_ref` and a truncated fingerprint. Keys must never appear in argv, history, UI echo, errors, logs, or the audit JSONL.
- TUI screenshot exports must use terminal cell widths and preserve combining characters; verify mixed CJK/Latin text visually rather than treating codepoint counts as glyph widths.
- TUI resize messages may arrive after a widget unmounts; ignore those stale notifications. Screenshot tests must capture after a completed refresh rather than relying on a timer delay or CPU-idle pause alone.
- Modal screens must retain their Escape handling. Resize tests must wait for the screen's target size as well as refresh completion because Textual debounces resize delivery.
- `docs/development-plan-2026-11.md`: prioritized follow-up plan; check its baseline and distinguish proposed work from implemented behavior before using it.

## Build, Test, and Development Commands

Use Python 3.11+, Node.js 22+, and Git. Run from the repository root:

- `make install`: create `.venv`, install Python development dependencies, and run `npm ci`.
- `bash scripts/dev.sh`: launch FastAPI on port 8000 and Vite on 5173.
- `make dev` / `make frontend`: launch either service separately.
- `make lint` runs Ruff on src, scripts, tests, packaging, mcp/src and mcp/tests. `make typecheck` runs mypy for the host and Windows. PowerShell also checks the Linux target.
- `make contracts`: regenerate TypeScript response types and verification JSON Schema; CI runs `python scripts/generate_contracts.py --check`.
- `make test`: run pytest with coverage reporting and an 80% minimum.
- `cd frontend && npm test`: run Vitest.
- `cd frontend && npm run typecheck`: check TypeScript.
- `make build`: type-check and build the frontend.
- For MCP tests, run `python -m pip install -e ".[dev,mcp]"` and follow the component checks in `CONTRIBUTING.md`.
- `make release` builds the UI-enabled wheel/sdist, three platform installers and separate MCP and Skill ZIPs. `scripts/smoke_release.py` installs and checks the current-platform installer outside the checkout.

Windows equivalents use `.\scripts\make.ps1 <target>` and `.\scripts\dev.ps1`.

## Coding Style & Naming Conventions

Use four-space Python indentation, type annotations, snake_case functions/modules, and PascalCase classes. Ruff targets Python 3.11 with a 100-character line limit and import sorting. Match existing TypeScript: two-space indentation, double quotes, semicolons, PascalCase components, and camelCase functions. TypeScript strict mode is enabled; no frontend formatter or linter is configured.

## Testing Guidelines

Use pytest/pytest-cov for Python (`test_*.py`) and Vitest with React Testing Library/jsdom for frontend (`*.test.ts`, `*.test.tsx`). Add failing regression tests before fixes. New `MXR-<category>-<three-digit-number>` rules require positive and similar negative fixtures, false-positive analysis, and a primary-source reference. Add security regressions for boundary changes; cover accessible names, keyboard behavior, and responsive UI changes.

## Commit & Pull Request Guidelines

Use short conventional subjects: `feat:`, `fix:`, `docs:`, `test:`, or `chore:`; scopes are optional. Branch from current `main`. Follow `.github/pull_request_template.md`: explain the problem, evidence, linked issue, actual validation results, and contract changes. Update `CHANGELOG.md` for user-visible changes.

## Security & Agent Instructions

Never execute scanned repository code in the Web service. Preserve runner confirmation, command allowlists, `shell=False`, timeouts, redaction, and output limits. Keep static findings separate from hardware verification; never introduce percentage compatibility scores. See `CONTRIBUTING.md` and `docs/security.md`. Synchronize `AGENTS.md` and `CLAUDE.md` when both exist.
Keep `mxready.agent` out of the Web service and runner import graph. Preserve the workspace path guard, approval checks, command allowlists, `shell=False`, process-tree termination, bounded output, environment stripping, and audit redaction. Adding the agent must not weaken the Web guarantee that scanned repositories are never executed.

Finding reviews are append-only annotations bound to scan/rule/path and must never suppress static findings or alter verification. CI baseline policies must reject mismatched repositories or analysis conditions. Web batch submission reuses scan admission limits and must not silently retry uncertain POST requests.
Keep review pagination counts and rows in one read snapshot. Dashboard blocker trends include only completed scans with usable counts and timezone-aware timestamps; preserve total scan counts and latest task status when skipping invalid trend records.

Report changes must preserve legacy reports without occurrence/coverage metadata. Keep SARIF locations aligned with individual occurrences and document scan exclusions. Runner project commands require a clean commit-matching checkout before and after execution; environment inspection remains separate. See `docs/report-workflow.md`.
Treat operator alternatives as static migration candidates with explicit applicability and verification steps. Render only valid HTTPS reference links. Version revised guidance and document any required CI baseline regeneration.
Keep package declarations distinct from operator call evidence. Derive call guidance from statically resolved imports and preserve ambiguity when bindings or call options are unresolved.
Local CLI scans use a fresh execution ID and reserve all four output files exclusively; preserve existing reports and baseline files. Read and validate baseline policies before writing scan outputs.
Derive clean Git provenance from both Git status and the actual indexed paths. Apply the indexer's path exclusions when reporting missing tracked source from sparse checkouts. Keep workspace scans available and check CI scan coverage separately from source provenance.
Interactive scans and verification bundles use fresh output directories. TUI scan processes use argument arrays, bounded streamed output and process-tree cleanup on cancellation/exit; never execute arbitrary shell input or redirect process-global stdout from background threads. Offline JSON report viewing must label hardware status as an export snapshot because report JSON has no verification execution timestamp; do not claim current freshness from it. Escape terminal controls in displayed report text and bound report reads.

See `docs/architecture.md` for dependency directions and migration paths. Keep default rules and schemas inside package resources and verify installed artifacts outside the checkout. Task writes must preserve execution-token and lease checks; never mark all active jobs failed during application startup. Derive verification freshness when reading reports. Keep generated contracts synchronized with model changes and retain the dependency-free runner.

Release builds stage frontend resources in a temporary source tree; do not commit built UI into `src/` or put user data, virtual environments or dependency caches in release archives. Keep `mxready-serve` user data separate from the installation directory. Document runtime prerequisites and distinguish ZIP/wheel installers from self-contained native executables and from hardware verification.

Release acceptance follows `docs/release-acceptance.md`. Preserve candidate hashes, platform/Python details, command exit codes and logs with `scripts/smoke_release.py --evidence-dir <new-directory>`. Distinguish pip `--no-index` checks from an OS-level network-disconnected run. Expired executions currently become `SCAN_INTERRUPTED` and require a new scan; do not describe this as automatic task replay. Cross-platform installation, real process faults, historical database upgrades and MetaX hardware each require their own execution evidence.
