"""Hide secrets before a text goes to a file, and also personal data before it goes out of the machine.

A copy that stays on the machine keeps e-mail addresses, telephone numbers and IP addresses: they can be the
requirement. A match with only short lower-case words is a name (`sk-learn-pipeline`), so it stays.
"""
import re

HIDDEN = "<redacted>"
PREFIX = re.compile(r"(?:\b|(?<=/bot))(?:(?:sk|pypi|xai|gsk|pplx|hf|glpat|npm|whsec|vc[pkia]|sbp|sb_secret|dop_v1|GOCSPX|github_pat|gh[oprsu]|[sr]k_(?:live|test)|xox[a-z]|xapp)[-_]"
                    r"[A-Za-z0-9_\-]{16,}|ya29\.[A-Za-z0-9_\-]{16,}|SG\.[A-Za-z0-9_\-]{16,}\.[A-Za-z0-9_\-]{16,}|AIza[A-Za-z0-9_\-]{35}|(?:AKIA|ASIA)[0-9A-Z]{16}"
                    r"|\d{8,10}:[A-Za-z0-9_\-]{35}|eyJ[A-Za-z0-9_\-]+\.eyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+)")
PEM = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY(?: BLOCK)?-----.*?(?:-----END [A-Z ]*PRIVATE KEY(?: BLOCK)?-----|\Z)", re.S)
QUOTE = r"(?:\\?[\"'])?"  # also as JSON in a string
KEY = (r"(?:api[_-]?key|(?:access|private|secret|account)[_-]?key|token|secret|passw(?:or)?d|passphrase|(?<![A-Za-z])pass|pgpass|pwd|authorization|cookie)"
       + QUOTE + r"\]?")
FLAG = re.compile(r"(?i)((?<!\S)--(?:[a-z\-]{1,30}-)?(?:api-key|token|secret|password|passphrase)\s+)[^\s-]\S*")
VALUES = (  # the name stays, the value goes
    re.compile(rf"(?i)(\bauthorization{QUOTE}\]?\s*[:=]\s*{QUOTE}(?:(?:basic|digest|ntlm|negotiate|bearer|token)\s+|[a-z][\w\-]*\s+(?=[^\s\"']*\d)(?=[^\s\"']{{8}})))[^\s\"'\\]+"),
    # all cookies of a line, if one of them has the form of a secret
    re.compile(rf"(?i)(\bcookie{QUOTE}\]?\s*[:=]\s*{QUOTE})(?=[^\n\"']*=(?!\d+\b)(?=[^\s;\"']{{0,200}}\d)[^\s;\"']{{8}})[^\n\"'\\]+"),
    re.compile(r"(?i)(\bbearer\s+)(?=\S*\d)[A-Za-z0-9._\-+/=]{8,}"),
    re.compile(r"(?i)(\b[a-z][a-z0-9+.\-]{0,20}://[^/\s@:]{0,100}:)[^/\s\"']+(?=@)"),  # the password in a URL, which can hold an @
    re.compile(r"(\bhooks\.slack\.com/services/)[^\s\"']+"),
    # quoted; or directly after "="; or six characters with a digit, so that "password: at least 8 characters" stays
    # but not a comparison, a color, a count or an empty value
    re.compile(rf"(?i)({KEY}(?:\s*(?:=>|[:=])\s*(?=\\?[\"'])|=(?=[^\s\"'>])|\s*(?:=>|[:=])\s*(?=[^\s,;\"'\d]{{0,200}}\d)(?=[^\s,;\"']{{6}})))"
               r"(?!<redacted>|=|#[0-9a-f]{3,8}\b|(?:none|null|true|false|\d{1,3})(?=[\s\"',;&%)\]}\\]|\Z))(?:\\\"[^\"\n]+\"|\"(?:\\.|[^\"\\\n])+\"|'(?:\\.|[^'\\\n])+'|\\?[\"'][^\"'\n]+(?=\n|\Z)|[^\s,;\"'&]+)"),
    # the name of a variable: SECRET_KEY_BASE, RAILS_MASTER_KEY, but not a path or another variable
    re.compile(rf"((?<![A-Z0-9_])[A-Z0-9_]{{0,40}}(?:KEY|SECRET|TOKEN|PASSW)[A-Z0-9_]{{0,20}}{QUOTE}\]?\s*(?:=>|[:=])\s*{QUOTE})(?![/.$<])(?=[^\s\"']{{0,200}}\d)[^\s\"',;&]{{16,}}"),
    FLAG,
    re.compile(r"(\bcurl\b(?:[^\n|;]|\\\n){0,300}?\s(?:-u\s*|--user[\s=]+)[\"']?[^\s:\"']+:)[^\s\"']+"),
)
SHORT = re.compile(r"(\b(?:(?:mysql|mysqldump|mariadb)\b[^\n|;]{0,300}?\s-p|sshpass\s+-p\s*|(?:docker|podman|helm)\b[^\n|;]{0,300}?\blogin\b[^\n|;]{0,300}?\s-p\s*"
                   r"|redis-cli\b[^\n|;]{0,300}?\s-a\s+))(?:\"[^\"\n]*\"|'[^'\n]*'|[^\s\"']\S*)")  # short options for a password
VALUES += (SHORT,)
# For a text that goes out of the machine: each value after the name of a secret, up to the end of the line or, after "=",
# to the next space. It can hide a sentence. Only a complete color, count or empty value stays.
OUT = KEY.replace("[_-]?", "[ _-]?").replace("(?:api", "(?:credentials?|passcode|(?:master|signing|encryption|auth|ssh|license)[ _-]?key|api", 1).replace("pwd|authorization|cookie)", "pwd|authorization|cookie)s?", 1)
NAME = rf"(?<![A-Z0-9_])[A-Z0-9_]{{0,40}}(?:KEY|SECRET|TOKEN|PASSW)(?:[A-Z]{{0,4}}|[0-9_][A-Z0-9_]{{0,20}}){QUOTE}\]?"
VALUE = r"(?:(?:\\\"[^\n]*?\\\"|\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*')(?=[\s,;&)\]}]|\Z)|[\"'][^\n]*|(?=[^\s\"'])\S+)"
PLAIN = r"(?:#[0-9a-f]{3,8}|none|null|true|false|\d{1,3})[)\]},;\"'.]*"
STRICT = (
    *(re.compile(rf"({k}[ \t]*[?:]?=>?[ \t]*)(?!=|(?i:{PLAIN})(?:\s|\Z)){VALUE}") for k in (f"(?i:{OUT})", NAME)),
    *(re.compile(rf"({k}[ \t]*:[ \t]*)(?!(?i:{PLAIN})[ \t]*(?:\n|\Z))[^\s][^\n]*") for k in (f"(?i:{OUT})", NAME)),
    re.compile(r"(?i)(\bbearer\s+)[^\s\"']{8,}"),
    re.compile(r"(?i)((?<![A-Za-z0-9])_auth\s*=\s*|[?&](?:key|auth|sig|signature)=)[^\s\"'&]+"),  # npm, and a parameter of a URL
    re.compile(rf"(?i)((?<!\S)--(?:[a-z\-]{{1,30}}-)?(?:api-key|token|secret|password|passphrase)[ \t]+)(?!-){VALUE}"),
    re.compile(r"(?i)(\b[a-z][a-z0-9+.\-]{0,20}://[^/\s@:]{0,100}:)\S+(?=@)"),
    re.compile(rf"(\bcurl\b(?:[^\n|;]|\\\n){{0,300}}?\s(?:-u\s*|--user[\s=]+)){VALUE}"),
)
WORDS = ("key", "token", "secret", "pass", "pwd", "auth", "cookie", "bearer", "://", "slack", "curl", "credential", "mysql", "mariadb", "login", "redis")  # no rule of VALUES matches without one
PERSONAL = re.compile("|".join((
    # e-mail, but not git@github.com:org/repo; the limits keep the scan linear
    r"(?<![A-Za-z0-9._%+\-])[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9\-]{1,63}(?:\.[A-Za-z0-9\-]{1,63})*\.[A-Za-z]{2,24}(?![A-Za-z0-9\-:])",
    r"(?<![A-Za-z0-9])(?:\+[1-9]\d{6,14}|\(?[2-9]\d{2}\)?[-.\s][2-9]\d{2}[-.\s]\d{4})(?![A-Za-z0-9])",  # phone
    r"(?<![A-Za-z0-9.])(?:(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\.){3}(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)(?![A-Za-z0-9])",
    r"(?<![A-Za-z0-9:])(?:(?:[0-9A-Fa-f]{1,4}:){7}[0-9A-Fa-f]{1,4}|(?=:{0,2}[0-9A-Fa-f])(?=[0-9A-Fa-f:]{0,37}::)(?:[0-9A-Fa-f]{0,4}:){2,7}[0-9A-Fa-f]{0,4}(?:\.\d{1,3}){0,3})(?![A-Za-z0-9:])",
)))


def redact_text(text: str, personal: bool = True) -> str:
    text = PEM.sub(f"-----BEGIN PRIVATE KEY----- {HIDDEN}", text)
    low = text.lower()
    for rule in (*(STRICT if personal else ()), *VALUES) if any(w in low for w in WORDS) else ():
        # "a --password sets the login": in a copy for this machine, one plain word is a word
        text = rule.sub(lambda m: m[0] if rule is FLAG and not personal and re.search(r"\s[a-z]+$", m[0]) else m[1] + HIDDEN, text)
    text = PREFIX.sub(lambda m: HIDDEN if re.search(r"[A-Z0-9]|[a-z]{16}", m[0][4:]) else m[0], text)
    return PERSONAL.sub(HIDDEN, text) if personal else text
