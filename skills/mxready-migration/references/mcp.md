# Using MXReady tools

Inspect the available tool schemas first. Older servers expose five tools and may lack finding numbers, source metadata and comparison support. Fall back to direct review of available evidence when a tool is missing.

1. Prefer an existing `get_report(scan_id)` for the requested scan. For a public URL, call `scan_repository(repo_url, ref)` with the intended commit if known. A branch may advance. Record the actual returned commit. On timeout with a scan ID, poll `get_scan(scan_id)` for the original task and fetch its report when completed. Stop on failure, cancellation or a bounded waiting period. Avoid duplicate submissions.
2. For uncommitted edits, only use `scan_workspace()` if enabled and the user has authorized sharing local evidence with this client. The host fixes one trusted checkout at startup. No path is accepted. Check returned repository and source against the intended project. These snapshots live in memory for four scans and disappear on restart. Do not use a public URL rescan to measure uncommitted changes.
3. Use `get_migration_plan(scan_id, page)` for prioritized groups. Each task has up to three sample locations. Use `get_report` for all findings, keeping the same ID and filters while advancing `next_cursor` until null. `number` is the original one-based finding index, independent of sorting or filters. Task rank is a different value.
4. Use `get_finding_detail(scan_id, number, page)` for occurrences and references. Read additional pages up to `pages` as needed. Empty `hits` with a nonzero count means only aggregate evidence was recorded. `explain_rule(rule_id)` describes the currently loaded rule. Check its version against the scan. `list_rules` can filter by severity or category.
5. Use `compare_reports(baseline_id, current_id)` for the delta. Use `group` values `added`, `removed`, `retained`, `changes` or `blockers` and one-based pages. Removed rows have no current finding number. Report errors as unavailable evidence. A null blocker delta cannot be treated as zero.

Example tool arguments for the report behind an active plan

```json
{"scan_id":"<current scan ID>","number":1,"page":1}
```
