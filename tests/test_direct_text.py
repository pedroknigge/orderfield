"""The two readers of free text: the items of a plan, and what must not leave the machine."""
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from direct.items import items  # noqa: E402
from direct.redact import redact_text  # noqa: E402


class Items(unittest.TestCase):
    def test_an_item_keeps_its_wrapped_lines(self):
        self.assertEqual(items("- [x] first item that\n  wraps here\n  - nested item one\n1. numbered item\n2) with a bracket\n"),
                         [("first item that wraps here", 1, 2), ("nested item one", 3, 3), ("numbered item", 4, 4), ("with a bracket", 5, 5)])

    def test_code_rules_and_bold_text_are_no_items(self):
        self.assertEqual(items("```\n- in a block\n```\n---\n**bold** paragraph\n- **\n- ```sh\n  - in a block\n  ```\n~~~~\n- x y z here\n~~~\n~~~~\n"), [])

    def test_a_heading_with_an_identifier_is_an_item(self):
        self.assertEqual([t for t, _, _ in items("# Plan\n## REQ-002 Login works\n## P0 — first\n### C5. Check it\n## SHA-256 sums\n## R1: Alpha\n")],
                         ["REQ-002 Login works", "C5. Check it", "R1: Alpha"])

    def test_the_same_item_counts_one_time(self):
        self.assertEqual(len(items("- the same item\n- The same item\n")), 1)


class Redact(unittest.TestCase):
    def test_secrets_go(self):
        for text, secret in (("Authorization: Basic dXNlcjpwYXNz", "dXNl"), ('{"password": "hunter two"}', "hunter"), ("DB_PASSWORD=abc123", "abc123"),
                             ("mysql://root:hunter2@localhost/x", "hunter2"), ("curl --token abcdef x", "abcdef"),
                             ('export AWS_SECRET_ACCESS_KEY="abc/def"', "abc/def"), ("authorization: Bearer abc.def.ghi12345", "abc.def"),
                             ("ghp_" + "a1" * 18, "a1a1"), ("AKIA" + "ABCD" * 4, "ABCDABCD"), ("me@example.com", "example"), ("+5491122334455", "549112"),
                             ("-----BEGIN RSA PRIVATE KEY-----\nMIIabc\n", "MIIabc")):
            self.assertNotIn(secret, redact_text(text), text)

    def test_a_text_that_goes_out_has_no_value_after_the_name_of_a_secret(self):
        for text, secret in (("PASSWORD: correcthorse", "correct"), ("token: abcdefghijkl", "abcdef"), ("bearer abcdefghijkl", "abcdef"), ("secret = letters", "letters"),
                             ("passphrase: correct horse battery", "battery"), ("Authorization: ApiKey letters", "letters"), ("MASTER_KEY=abcdefghijk", "abcdef"),
                             ("password: p&sswordlong", "long"), ("password: abc,defghij", "defg"), ("Cookie: theme=dark; session=abcdefghijkl", "session"),
                             ("password: 123-secretpass", "secret"), ("'password' => 'letters',", "letters"), ("password := letters", "letters"), ("passwords: hunter swordfish", "hunter"), ("api_keys = correcthorse", "correct"),
                             ("DB_PASSWORDS: abc", "abc"), ('password: "hunter", "swordfish"', "fish"), ("password='don't tell anyone'", "tell"), ("password=007-bondx", "bond"), ("password: true love waits", "love"), ("password: null-terminated9", "term"),
                             ("API key: a1b2c3d4e5f6g7h8", "a1b2"), ("private key = abcdef", "abc"), ('{"password": "a\\"bcd"}', "bcd"), ("DB_PASSWORD=$ecret1", "ecret1"),
                             ("SECRET_KEY=/abc/def", "abc"), ('--password "two words" x', "words"), ("postgres://u:p/s@s@host/db", "p/s"), ('curl -u "me:pa ss" http://x', "ss"),
                             ("_auth=dXNlcjpwYXNz", "dXNl"), ("//r.x/:_auth = dXNlcjpwYXNz", "dXNl"), ("https://api.x.com/?key=letters&x=1", "letters"), ("https://x.com/a?b=1&sig=abcdef", "abcdef"), ("host 2001:db8::1 is down", "db8"), ("fe80::1%en0", "fe80"), ("::ffff:10.1.2.3", "10.1")):
            self.assertNotIn(secret, redact_text(text), text)

    def test_normal_text_stays(self):
        for text in ("the token is good", "git@github.com:o/r.git", "max_tokens: 500", "sk-learn-pipeline-abc", "version 1.2.3", "2026-12-27 19:51:06", "std::vector", "if token==other:",
                     "password:\nthe next line", "token: 12", "color token: #0af",
                     "def f(token=None)", "pass=113 fail=0", "KEYBOARD: x", "https://example.com:80/a"):
            self.assertEqual(redact_text(text), text)

    def test_the_copy_on_this_machine_keeps_what_can_be_a_requirement(self):
        for text in ("write to sales@acme.com or +5491122334455; the API runs on 192.168.1.20", "password: at least 8 characters",
                     "color token: #0af", "version 1.15.3.0", "docker run -u 1000:1000 x", "pass: 113 tests", "sk-learn-pipeline-abc-defgh",
                     "design token: #0af123 for buttons", "the CLI has a --token option and --password sets it", "pass=113 fail=0", "if token==other:", "def f(token=None)",
                     "the cookie: SameSite=Lax; Max-Age=31536000", "KEY_FILE=/etc/ssl/2026/server.pem", "PRIMARY_KEY=id"):
            self.assertEqual(redact_text(text, personal=False), text)

    def test_common_forms_of_a_secret(self):
        k = "aB3" * 8
        for text in ("DB_PASS=" + k, "PGPASSWORD=" + k, "JWT_SECRET_KEY=" + k, "{'token': '" + k + "'}", '"access_token":"' + k + '"', "clientSecret: " + k,
                     "AccountKey=" + k, "Cookie: sid=" + k, "curl -s -u admin:" + k + " http://x", "--api-key " + k, "_authToken=" + k, "npm_" + k, "gsk_" + k, "pypi-" + k, "SECRET_KEY_BASE=" + k, "RAILS_MASTER_KEY: " + k, "APP_KEY=base64:" + k + "=", "API_KEY_PROD='" + k + "'",
                     "whsec_" + k, "GOCSPX-" + k, "ya29." + k, f"SG.{k}.{k}", "xapp-1-" + k, "vcp_" + k, "sb_secret_" + k, "hf_" + k, "sk_live_" + k,
                     "https://hooks.slack.com/services/T0/B0/" + k, "123456789:" + "aB3x-" * 7,
                     "https://api.telegram.org/bot123456789:" + "aB3x-" * 7 + "/getMe", "Cookie: lang=en; session=" + k, "curl -uadmin:" + k, "curl --user=admin:" + k,
                     "curl -s \\\n  -u admin:" + k, 'curl -d "{\\"password\\": \\"' + k + '\\"}"', "Authorization: ApiKey " + k, "headers['X-Api-Key'] = '" + k + "'",
                     'DB_PASSWORD="' + k, "mysql -u root -p" + k + " db", "sshpass -p " + k + " ssh h", "docker login -u me -p " + k, "redis-cli -a " + k,
                     "'password' => '" + k + "',", "MASTER_KEY => " + k, ':api_key => "' + k + '"',
                     "-----BEGIN PGP PRIVATE KEY BLOCK-----\n" + k + "\n-----END PGP PRIVATE KEY BLOCK-----"):
            out = redact_text(text, personal=False)
            self.assertNotIn(k, out, text)
            self.assertNotIn("aB3x", out)
        self.assertEqual(redact_text("psql postgres://u:p@ss@h/db", personal=False), "psql postgres://u:<redacted>@h/db")
        for text in ('{"password": "ab\\"cd1234", "x": 1}', "password: 'ab\\'cd1234' x"):
            self.assertNotIn("cd1234", redact_text(text, personal=False), text)

    def test_long_text_is_fast(self):
        t = time.time()
        redact_text("x.y_z-" * 100_000)
        redact_text("token:" * 10_000)
        redact_text("KEY_" * 20_000)
        redact_text('token:"' * 10_000)
        self.assertLess(time.time() - t, 5)


if __name__ == "__main__":
    unittest.main()
