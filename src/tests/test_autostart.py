import sys
import unittest
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC_DIR))

from autostart import MAC_LABEL, render_launchd_plist, render_systemd_unit


class AutoStartTemplateTests(unittest.TestCase):
    def test_render_systemd_unit_has_execstart(self):
        repo = Path("/opt/claim-ai-id")
        sh = repo / "scripts" / "claim-ai-id.sh"
        text = render_systemd_unit(sh, repo)
        self.assertIn(f"WorkingDirectory={repo}", text)
        self.assertIn(f"ExecStart={sh} heartbeat", text)

    def test_render_launchd_plist_has_label_and_args(self):
        repo = Path("/opt/claim-ai-id")
        sh = repo / "scripts" / "claim-ai-id.sh"
        text = render_launchd_plist(sh, repo)
        self.assertIn(f"<string>{MAC_LABEL}</string>", text)
        self.assertIn(f"<string>{sh}</string>", text)
        self.assertIn("<string>heartbeat</string>", text)


if __name__ == "__main__":
    unittest.main()

