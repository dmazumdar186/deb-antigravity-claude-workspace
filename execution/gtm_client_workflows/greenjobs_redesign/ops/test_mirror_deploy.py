"""Offline test for mirror_deploy.inject (banner, idempotent, mailto only)."""
import sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mirror_deploy as M  # noqa: E402


class T(unittest.TestCase):
    def test_inject_idempotent(self):
        d = Path(tempfile.mkdtemp())
        (d / "a.html").write_text('<html><body class="x"><p>hi</p></body></html>', encoding="utf-8")
        self.assertEqual(M.inject(d), 1)
        self.assertEqual(M.inject(d), 0)
        t = (d / "a.html").read_text(encoding="utf-8")
        self.assertEqual(t.count("Temporary read-only copy"), 1)
        self.assertIn("mailto:", t)
        self.assertNotIn("<form", M.BANNER)


if __name__ == "__main__":
    unittest.main()
