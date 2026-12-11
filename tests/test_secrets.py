import unittest

from clever_trade.secrets import SecretsError, load_ssm_parameters


class FakeSsm:
    def __init__(self, pages):
        self.pages = pages
        self.requests = []

    def get_parameters_by_path(self, **request):
        self.requests.append(request)
        return self.pages[len(self.requests) - 1]


class SecretsTests(unittest.TestCase):
    def test_allowed_names_are_loaded_across_pages_without_overriding(self):
        ssm = FakeSsm([
            {"Parameters": [{"Name": "/clever-trade/dev/SMTP_USER", "Value": "bot"},
                            {"Name": "/clever-trade/dev/UNRELATED", "Value": "x"}], "NextToken": "t"},
            {"Parameters": [{"Name": "/clever-trade/dev/SMTP_APP_PASSWORD", "Value": "pw"},
                            {"Name": "/clever-trade/dev/MAIL_TO", "Value": "other"},
                            {"Name": "/clever-trade/dev/SEC_USER_AGENT", "Value": ""}]},
        ])
        environ = {"MAIL_TO": "already-set"}
        names = load_ssm_parameters("/clever-trade/dev/", environ, ssm)
        self.assertEqual(names, ("SMTP_APP_PASSWORD", "SMTP_USER"))
        self.assertEqual(environ, {"MAIL_TO": "already-set", "SMTP_USER": "bot", "SMTP_APP_PASSWORD": "pw"})
        self.assertTrue(ssm.requests[0]["WithDecryption"])
        self.assertEqual(ssm.requests[1]["NextToken"], "t")

    def test_errors_do_not_leak_and_prefix_is_validated(self):
        class Denied:
            def get_parameters_by_path(self, **request):
                error = Exception("secret-value-in-message")
                error.response = {"Error": {"Code": "AccessDeniedException"}}
                raise error
        with self.assertRaises(SecretsError) as caught:
            load_ssm_parameters("/clever-trade/prod/", {}, Denied())
        self.assertIn("AccessDeniedException", str(caught.exception))
        self.assertNotIn("secret-value", str(caught.exception))
        with self.assertRaises(SecretsError):
            load_ssm_parameters("clever-trade/prod", {}, Denied())


if __name__ == "__main__":
    unittest.main()
