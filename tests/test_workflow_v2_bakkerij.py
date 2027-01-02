import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class BakeryWorkflowContractTests(unittest.TestCase):
    def setUp(self):
        self.source = (ROOT / ".github/workflows/bakkerij.yml").read_text(encoding="utf-8")
        self.config = (ROOT / "worker/wrangler.jsonc").read_text(encoding="utf-8")

    def test_only_dispatch_with_choice_decision(self):
        self.assertIn("workflow_dispatch:", self.source)
        self.assertIn("type: choice", self.source)
        self.assertIn("options: [ja, nee]", self.source)
        for forbidden in ("schedule:", "pull_request", "push:"):
            self.assertNotIn(forbidden, self.source)

    def test_every_click_is_queued_and_writes_only_bakkerij_json_on_data(self):
        # Eigen groep met wachtrij: in ah-state vervangt een scan of volgende klik een wachtende klik.
        self.assertIn("group: ah-bakkerij", self.source)
        self.assertNotIn("group: ah-state", self.source)
        self.assertIn("queue: max", self.source)
        self.assertNotIn("cancel-in-progress", self.source)
        self.assertIn("git pull --rebase origin data", self.source)
        self.assertIn("HEAD:data", self.source)
        self.assertIn("git add bakkerij.json", self.source)
        self.assertNotIn("git add -A", self.source)

    def test_inputs_reach_the_shell_only_via_env(self):
        run_lines = [line for line in self.source.splitlines() if "run:" in line]
        for line in run_lines:
            self.assertNotIn("${{ inputs.", line)

    def test_worker_has_no_preview_urls(self):
        self.assertIn('"preview_urls": false', self.config)

    def test_worker_dispatches_it_via_config(self):
        self.assertIn('"BAKERY_WORKFLOW_FILE": "bakkerij.yml"', self.config)

    def test_scan_gets_link_settings(self):
        scan = (ROOT / ".github/workflows/scan.yml").read_text(encoding="utf-8")
        self.assertIn("${{ vars.BAKERY_URL }}", scan)
        self.assertIn("${{ secrets.BAKERY_LINK_SECRET }}", scan)


if __name__ == "__main__":
    unittest.main()
