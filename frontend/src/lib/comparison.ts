import type { Finding, ScanReport } from "../api/types";

function key(finding: Finding) {
  return JSON.stringify([finding.rule_id, finding.relative_path, finding.severity]);
}

function unmatchedByFile(findings: Map<string, Finding>, other: Map<string, Finding>) {
  const groups = new Map<string, Finding[]>();
  for (const [id, finding] of findings) {
    if (other.has(id)) continue;
    const identity = JSON.stringify([finding.rule_id, finding.relative_path]);
    const group = groups.get(identity);
    if (group) group.push(finding);
    else groups.set(identity, [finding]);
  }
  return groups;
}

export function compareReports(baseline: ScanReport, current: ScanReport) {
  const normalize = (url: string) => url.replace(/\.git\/?$/, "").replace(/\/$/, "").toLowerCase();
  if (normalize(baseline.repository.url) !== normalize(current.repository.url)) {
    throw new Error("只能对比同一仓库的报告。");
  }
  const before = new Map(baseline.findings.map((finding) => [key(finding), finding]));
  const after = new Map(current.findings.map((finding) => [key(finding), finding]));
  const previous = new Map([...before].filter(([id]) => after.has(id)));
  const unmatchedBefore = unmatchedByFile(before, after);
  for (const [identity, candidates] of unmatchedByFile(after, before)) {
    const old = unmatchedBefore.get(identity);
    if (old?.length === 1 && candidates.length === 1) previous.set(key(candidates[0]), old[0]);
  }
  const retainedBefore = new Set([...previous.values()].map(key));
  const changes = current.findings.flatMap(after => {
    const old = previous.get(key(after));
    return old && (old.severity !== after.severity || old.count !== after.count)
      ? [{ before: old, after }] : [];
  });
  return {
    changes,
    severityChanged: changes.filter(c => c.before.severity !== c.after.severity).map(c => c.after),
    countChanged: changes.filter(c => c.before.count !== c.after.count).map(c => c.after),
    added: current.findings.filter((finding) => !previous.has(key(finding))),
    removed: baseline.findings.filter((finding) => !retainedBefore.has(key(finding))),
    retained: current.findings.filter((finding) => previous.has(key(finding))),
    conditionsChanged: baseline.ruleset_digest !== current.ruleset_digest
      || baseline.ruleset_version !== current.ruleset_version
      || baseline.extra_ruleset_version !== current.extra_ruleset_version
      || baseline.tool_version !== current.tool_version
      || JSON.stringify(Object.entries(baseline.analysis_config).sort()) !== JSON.stringify(Object.entries(current.analysis_config).sort()),
  };
}
