import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class WatchdogWorkflowContractTests(unittest.TestCase):
    def setUp(self):
        self.source = (ROOT / ".github/workflows/watchdog.yml").read_text(encoding="utf-8")

    def test_runs_on_its_own_schedule_in_both_utc_hours_and_by_hand(self):
        self.assertIn("schedule:", self.source)
        self.assertIn("cron: '5 16,17 * * *'", self.source)  # 18:05 Amsterdam, zomer en winter
        self.assertIn("workflow_dispatch:", self.source)
        for forbidden in ("pull_request", "push:"):
            self.assertNotIn(forbidden, self.source)

    def test_is_read_only_and_never_writes_or_pushes(self):
        self.assertIn("contents: read", self.source)
        for forbidden in ("contents: write", "git push", "git commit", "HEAD:data", "HEAD:main"):
            self.assertNotIn(forbidden, self.source)

    def test_has_own_concurrency_group_so_scans_never_wait(self):
        self.assertIn("group: ah-watchdog", self.source)
        self.assertNotIn("group: ah-state", self.source)

    def test_uses_mail_secrets_only_and_never_touches_ah_or_worker_tokens(self):
        for name in ("RESEND_API_KEY", "AH_MAIL_FROM", "AH_MAIL_TO"):
            self.assertIn("${{ secrets.%s }}" % name, self.source)
        self.assertNotIn("AH_REFRESH_TOKEN", self.source)
        self.assertNotIn("GITHUB_TOKEN", self.source)

    def test_runs_the_watchdog_command_and_forces_it_when_started_by_hand(self):
        self.assertIn(
            "python -m ah_scanner.cli watchdog --data-root ../state --mail $FORCE", self.source
        )
        self.assertIn("github.event_name == 'workflow_dispatch'", self.source)
        self.assertIn("'--force'", self.source)


if __name__ == "__main__":
    unittest.main()
