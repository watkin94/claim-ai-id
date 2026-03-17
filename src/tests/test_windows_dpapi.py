import os
import sys
import tempfile
import unittest
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC_DIR))


@unittest.skipUnless(os.name == "nt", "Windows-only test")
class WindowsDpapiTests(unittest.TestCase):
    def test_dpapi_roundtrip(self):
        from lib.windows_dpapi import protect, unprotect

        pt = b"hello-secret"
        ct = protect(pt)
        self.assertNotEqual(ct, pt)
        pt2 = unprotect(ct)
        self.assertEqual(pt2, pt)

    def test_config_plaintext_key_migrates_to_dpapi(self):
        from lib.config import load_config, paths

        with tempfile.TemporaryDirectory() as td:
            p = paths(Path(td))
            p.config_dir.mkdir(parents=True, exist_ok=True)
            p.config_env.write_text(
                "\n".join(
                    [
                        "SUPERINDIV_API_KEY=sk_live_abc",
                        "SUPERINDIV_AGENT_SLUG=test-slug",
                        "SUPERINDIV_PLATFORM_URL=https://api.superindiv.com",
                        "GATEWAY_URL=http://127.0.0.1:18789",
                        "",
                    ]
                ),
                encoding="utf-8",
            )

            cfg, err = load_config(p, "https://api.superindiv.com", "http://127.0.0.1:18789")
            self.assertIsNone(err)
            self.assertEqual(cfg.get("SUPERINDIV_API_KEY"), "sk_live_abc")

            # Plaintext should be redacted from config.env after migration.
            text = p.config_env.read_text(encoding="utf-8")
            self.assertNotIn("sk_live_abc", text)
            self.assertTrue((p.config_dir / "api_key.dpapi").exists())


if __name__ == "__main__":
    unittest.main()

