# Comparing evidence and handing off hardware checks

## Static comparison

Use two distinct scan IDs for the same normalized repository. If the same ID has different contents, stop and obtain fresh scans. Compare tool version, base and extra ruleset versions, ruleset digest and analysis configuration. Differences or missing digests allow descriptive comparison only. Check indexed input digests, working-tree state, changed paths, exclusions, skipped reasons, and analyzed file counts independently.

Match findings by rule ID and case-sensitive relative path, preserving severity groups. A moved line alone need not be a new finding. Verify ambiguous matches by hand. Count added, removed and retained groups separately. A retained item can change severity and hit count simultaneously. Report new or increased blockers only when the baseline is comparable. Check renames or lost coverage before calling a disappearance a remediation.

If tools are unavailable, use the supplied JSON or request a fresh scan when needed. Never manufacture a delta. For a changed checkout without two comparable scans, label the remaining work explicitly.

## Hardware handoff

A static comparison cannot establish execution success. For proposed hardware checks, distinguish environment inspection from project execution. Use the user's authorized runner on the target machine. Inspect the manifest and commands first. Project commands require explicit approval and a clean checkout matching the manifest commit before and after execution. A dirty snapshot needs a reviewed commit and a matching fresh scan before that handoff. Do not commit or upload on the user's behalf without authorization.

Capture platform, Python, accelerator and toolchain versions, commit, command exit codes and bounded redacted logs. Request a clean build, import, minimal device call, reference numerical tests with justified tolerances, and a separate performance baseline. Verify the target device was used. Record skips and fallback paths. Do not reuse an older hardware result for new working-tree changes.
