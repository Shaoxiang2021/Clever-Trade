import tempfile
import unittest
from pathlib import Path

from clever_trade.localenv import load_env_file


class LoadEnvFileTests(unittest.TestCase):
    def write(self, text):
        handle = tempfile.NamedTemporaryFile("w", suffix=".env", delete=False, encoding="utf-8")
        handle.write(text)
        handle.close()
        self.addCleanup(Path(handle.name).unlink)
        return Path(handle.name)

    def test_parses_values_quotes_export_and_comments(self):
        path = self.write(
            "# comment\n\n"
            "SEC_USER_AGENT=\"Clever-Trade test contact@example.test\"\n"
            "export TWELVE_DATA_API_KEY=abc123  # trailing comment\n"
            "HASH_INSIDE='a #b'\n"
        )
        env = {}
        self.assertEqual(load_env_file(path, env), ("SEC_USER_AGENT", "TWELVE_DATA_API_KEY", "HASH_INSIDE"))
        self.assertEqual(env, {
            "SEC_USER_AGENT": "Clever-Trade test contact@example.test",
            "TWELVE_DATA_API_KEY": "abc123",
            "HASH_INSIDE": "a #b",
        })

    def test_existing_environment_wins_and_empty_template_sets_nothing(self):
        path = self.write("TWELVE_DATA_API_KEY=from-file\nSEC_USER_AGENT=\n")
        env = {"TWELVE_DATA_API_KEY": "from-shell"}
        self.assertEqual(load_env_file(path, env), ())
        self.assertEqual(env, {"TWELVE_DATA_API_KEY": "from-shell"})

    def test_missing_file_is_fine(self):
        self.assertEqual(load_env_file(Path("/nonexistent/clever-trade.env"), {}), ())

    def test_malformed_line_reports_line_number_without_content(self):
        path = self.write("GOOD=1\nthis-is-secret-text\n")
        with self.assertRaises(ValueError) as caught:
            load_env_file(path, {})
        self.assertIn("line 2", str(caught.exception))
        self.assertNotIn("secret", str(caught.exception))

    def test_repository_template_sets_nothing(self):
        template = Path(__file__).resolve().parent.parent / ".env.example"
        self.assertEqual(load_env_file(template, {}), ())


if __name__ == "__main__":
    unittest.main()
