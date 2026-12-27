"""Hide secrets before a text goes to a file, and also personal data before it goes out of the machine.

A copy that stays on the machine keeps e-mail addresses, telephone numbers and IP addresses: they can be the
requirement. A match with only short lower-case words is a name (`sk-learn-pipeline`), so it stays.
"""
import re

HIDDEN = "<redacted>"
PREFIX = re.compile(r"\b(?:(?:sk|xai|gsk|pplx|hf|glpat|npm|whsec|vc[pkia]|sbp|sb_secret|dop_v1|GOCSPX|github_pat|gh[oprsu]|[sr]k_(?:live|test)|xox[a-z]|xapp)[-_]"
                    r"[A-Za-z0-9_\-]{16,}|ya29\.[A-Za-z0-9_\-]{16,}|SG\.[A-Za-z0-9_\-]{16,}\.[A-Za-z0-9_\-]{16,}|AIza[A-Za-z0-9_\-]{35}|(?:AKIA|ASIA)[0-9A-Z]{16}"
                    r"|\d{8,10}:[A-Za-z0-9_\-]{35}|eyJ[A-Za-z0-9_\-]+\.eyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+)")
PEM = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S)
KEY = (r"(?:api[_-]?key|(?:access|private|secret|account)[_-]?key|token|secret|passw(?:or)?d|passphrase|(?<![A-Za-z])pass|pgpass|pwd|authorization|cookie)"
       r"[\"']?")
VALUES = (  # the name stays, the value goes
    re.compile(r"(?i)(\bauthorization[\"']?\s*[:=]\s*[\"']?(?:basic|digest|ntlm|negotiate|bearer|token)\s+)[^\s\"']+"),
    re.compile(r"(?i)(\bbearer\s+)(?=\S*\d)[A-Za-z0-9._\-+/=]{8,}"),
    re.compile(r"(?i)(\b[a-z][a-z0-9+.\-]{0,20}://[^/\s@:]{0,100}:)[^/\s@]+(?=@)"),  # the password in a URL
    re.compile(r"(\bhooks\.slack\.com/services/)[^\s\"']+"),
    # quoted; or directly after "="; or six characters with a digit, so that "password: at least 8 characters" stays
    re.compile(rf"(?i)({KEY}(?:\s*[:=]\s*(?=[\"'])|=(?=[^\s\"'])|\s*[:=]\s*(?=[^\s,;\"']*\d)(?=[^\s,;\"']{{6}})))"
               r"(?!<redacted>)(?:\"[^\"\n]+\"|'[^'\n]+'|[^\s,;\"'&]+)"),
    re.compile(r"(?i)((?<!\S)--(?:[a-z\-]{1,30}-)?(?:api-key|token|secret|password|passphrase)\s+)[^\s-]\S*"),
    re.compile(r"(\bcurl\b[^\n|;]{0,300}?\s(?:-u|--user)\s+[\"']?[^\s:\"']+:)[^\s\"']+"),
)
WORDS = ("key", "token", "secret", "pass", "pwd", "auth", "cookie", "bearer", "://", "slack", "curl")  # no rule of VALUES matches without one
PERSONAL = re.compile("|".join((
    # e-mail, but not git@github.com:org/repo; the limits keep the scan linear
    r"(?<![A-Za-z0-9._%+\-])[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9\-]{1,63}(?:\.[A-Za-z0-9\-]{1,63})*\.[A-Za-z]{2,24}(?![A-Za-z0-9\-:])",
    r"(?<![A-Za-z0-9])(?:\+[1-9]\d{6,14}|\(?[2-9]\d{2}\)?[-.\s][2-9]\d{2}[-.\s]\d{4})(?![A-Za-z0-9])",  # phone
    r"(?<![A-Za-z0-9.])(?:(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\.){3}(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)(?![A-Za-z0-9])",
    r"(?<![A-Za-z0-9:])(?:(?:[0-9A-Fa-f]{1,4}:){7}[0-9A-Fa-f]{1,4}|::(?:[0-9A-Fa-f]{1,4}:){0,6}[0-9A-Fa-f]{1,4})(?![A-Za-z0-9:])",
)))


def redact_text(text: str, personal: bool = True) -> str:
    text = PEM.sub(f"-----BEGIN PRIVATE KEY----- {HIDDEN}", text)
    low = text.lower()
    for rule in VALUES if any(w in low for w in WORDS) else ():
        text = rule.sub(lambda m: m[1] + HIDDEN, text)
    text = PREFIX.sub(lambda m: HIDDEN if re.search(r"[A-Z0-9]|[a-z]{16}", m[0][4:]) else m[0], text)
    return PERSONAL.sub(HIDDEN, text) if personal else text
