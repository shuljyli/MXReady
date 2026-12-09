import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";

import { getVerification, listVerifications } from "../api/client";
import type { VerificationBuildEvidenceDetail, VerificationSummary } from "../api/types";
import { staticPassedFixture } from "../test/fixtures";
import { VerificationHistory } from "./VerificationHistory";

vi.mock("../api/client", () => ({ getVerification: vi.fn(), listVerifications: vi.fn() }));

const digest = "d".repeat(64);
const summary: VerificationSummary = {
  id: 1, uploaded_at: null, started_at: "2026-11-19T00:00:00Z",
  finished_at: "2026-11-19T00:01:00Z", expires_at: "2026-12-19T00:01:00Z",
  status: "verified", overall_status: "passed", repository_commit: "a".repeat(40),
  environment_fingerprint: "sha256:" + digest, runner_version: "1.0.2",
  check_count: 5, command_count: 1, is_latest: true,
};

it.each([
  ["match", "记录的摘要一致", "verified"],
  ["mismatch", "记录的来源或摘要不匹配", "verified"],
  ["unavailable", "证据不足，无法比对", "verified"],
  [null, "此结果未采集构建产物来源。", "verified"],
  ["unavailable", "证据不足，无法比对", "failed"],
] as const)("shows %s wheel evidence with %s for a %s run", async (status, label, runStatus) => {
  const run: VerificationSummary = {
    ...summary, status: runStatus, overall_status: runStatus === "failed" ? "failed" : "passed",
  };
  const evidence: VerificationBuildEvidenceDetail | null = status && {
    status,
    evidence: {
      schema_version: "1.0", upstream_commit: summary.repository_commit,
      command_id: "smoke", module: "widget", distribution: "widget-example",
      wheel_member: "widget/__init__.py", patch_sha256: digest, wheel_sha256: digest,
      observed_patch_sha256: digest, observed_wheel_sha256: digest, wheel_member_sha256: digest,
      probe: status === "unavailable" ? null : {
        origin: status === "mismatch" ? "different-file" : "distribution-file",
        module_file_sha256: status === "mismatch" ? null : digest,
        installed_wheel_sha256: digest,
      },
    },
  };
  vi.mocked(listVerifications).mockResolvedValue({ items: [run], total: 1, limit: 10, offset: 0 });
  vi.mocked(getVerification).mockResolvedValue({
    summary: run, checks: [], build_evidence: evidence,
    commands: runStatus === "failed" ? [{
      id: "smoke", status: "failed", return_code: 1, duration_ms: 10, stdout: "", stderr: "failed",
    }] : [],
  });
  render(<VerificationHistory report={staticPassedFixture} />);

  await userEvent.click(screen.getByText("验证详情与历史"));
  await userEvent.click(await screen.findByRole("button", {
    name: runStatus === "failed" ? /验证失败/ : /环境已验证/,
  }));
  expect(await screen.findByText(label)).toBeVisible();
  if (status !== null) {
    expect(screen.getByText(/无法认证供应链/)).toBeVisible();
    expect(screen.getByText("widget/__init__.py")).toBeVisible();
  }
  if (runStatus === "failed") {
    expect(screen.getByText("smoke · failed · 10ms")).toBeVisible();
    expect(screen.queryByText("记录的摘要一致")).toBeNull();
  }
});
