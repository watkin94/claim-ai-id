import sys
import unittest
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC_DIR))

from lib.config import parse_env


class ConfigTests(unittest.TestCase):
    def test_parse_env_ignores_comments_and_blank(self):
        env = parse_env(
            "\n".join(
                [
                    "# comment",
                    "",
                    "A=1",
                    "B = two",
                    "INVALID LINE",
                    "C= three=4",
                ]
            )
        )
        self.assertEqual(env["A"], "1")
        self.assertEqual(env["B"], "two")
        self.assertEqual(env["C"], "three=4")
        self.assertTrue("INVALID" not in env)


if __name__ == "__main__":
    unittest.main()
