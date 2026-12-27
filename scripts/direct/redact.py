"""Hide secrets and personal data before a text goes to a file or out of the machine.

The lower limits keep names such as `sk-learn-pipeline` and `hf_hub` readable.
"""
import re

HIDDEN = "<redacted>"
KEYS = re.compile("|".join((
    r"\bsk-(?:proj-|ant-)?[A-Za-z0-9_\-]{20,}\b",  # OpenAI, Anthropic
    r"\b[sr]k_(?:live|test)_[A-Za-z0-9]{16,}\b",  # Stripe
    r"\bxai-[A-Za-z0-9]{20,}\b",
    r"\bAIza[0-9A-Za-z_\-]{35}\b",  # Google
    r"\b(?:gh[oprsu]_[A-Za-z0-9]{16,}|github_pat_[A-Za-z0-9_]{16,})",
    r"\bglpat-[A-Za-z0-9_\-]{16,}\b",
    r"\bxox[abeprs]-[A-Za-z0-9\-]{8,}",  # Slack
    r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b",  # AWS
    r"\bhf_[A-Za-z0-9]{16,}\b",
    r"\bnpm_[A-Za-z0-9]{30,}\b",
    r"\beyJ[A-Za-z0-9_\-]+\.eyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+",  # JWT
    # e-mail, but not git@github.com:org/repo; the limits keep the scan linear
    r"(?<![A-Za-z0-9._%+\-])[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9\-]{1,63}(?:\.[A-Za-z0-9\-]{1,63})*\.[A-Za-z]{2,24}(?![A-Za-z0-9\-:])",
    r"(?<![A-Za-z0-9])(?:\+[1-9]\d{6,14}|\(?[2-9]\d{2}\)?[-.\s][2-9]\d{2}[-.\s]\d{4})(?![A-Za-z0-9])",  # phone
    r"(?<![A-Za-z0-9.])(?:(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\.){3}(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)(?![A-Za-z0-9])",
    r"(?<![A-Za-z0-9:])(?:(?:[0-9A-Fa-f]{1,4}:){7}[0-9A-Fa-f]{1,4}|::(?:[0-9A-Fa-f]{1,4}:){0,6}[0-9A-Fa-f]{1,4})(?![A-Za-z0-9:])",
)))
PEM = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S)
VALUES = (  # the name stays, the value goes
    re.compile(r"(?i)(\b(?:proxy-)?authorization[\"']?\s*[:=]\s*[\"']?(?:basic|digest|ntlm|negotiate|bearer|token)\s+)[^\s\"']+"),
    re.compile(r"(?i)(\bbearer\s+)[A-Za-z0-9._\-+/=]{8,}"),
    re.compile(r"(?i)(\b[a-z][a-z0-9+.\-]*://[^/\s@:]*:)[^/\s@]+(?=@)"),  # the password in a URL
    re.compile(r"(?i)((?<![A-Za-z0-9])(?:[A-Za-z0-9_\-]*[_\-])?(?:api[_-]?key|access[_-]?key|private[_-]?key|token|secret|password|passwd|authorization)"
               r"[\"']?\s*[:=]\s*)(?!<redacted>|(?:basic|digest|ntlm|negotiate|bearer|token)\s)(?:\"[^\"\n]+\"|'[^'\n]+'|[^\s,;\"']+)"),
    re.compile(r"(?i)((?<!\S)--(?:[a-z\-]+-)?(?:api-key|token|secret|password)\s+)[^\s-]\S*"),
)


def redact_text(text: str) -> str:
    text = PEM.sub(f"-----BEGIN PRIVATE KEY----- {HIDDEN}", text)
    for rule in VALUES:
        text = rule.sub(lambda m: m[1] + HIDDEN, text)
    return KEYS.sub(HIDDEN, text)
