"""Frozen, offline URL pattern screening used by the TICKET-53 dataset revision."""

import re
from collections import Counter
from urllib.parse import unquote

import pandas as pd

PATTERNS = {
    "EMAIL": r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,63}\b",
    "PASSWORD": r"(?i)[?&#;](?:password|passwd|pwd|pass|motdepasse)=[^&#;\s]+",
    "TOKEN": (
        r"(?i)[?&#;](?:access_token|refresh_token|auth_token|id_token|token|sessionid|"
        r"session_id|sid|jwt|auth|secret|client_secret)=[^&#;\s]+"
    ),
    "API_KEY": (
        r"(?i)[?&#;](?:api_key|apikey|access_key|secret_key|private_key|"
        r"aws_access_key_id|aws_secret_access_key)=[^&#;\s]+"
    ),
    "URL_CREDENTIALS": r"(?i)^(?:[a-z][a-z0-9+.-]*:)?//[^/@\s]+:[^/@\s]+@",
    "JWT": r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b",
    "KNOWN_SECRET_FORMAT": (
        r"\b(?:AKIA[A-Z0-9]{16}|ASIA[A-Z0-9]{16}"
        r"|ghp_[A-Za-z0-9]{30,}"
        r"|github_pat_[A-Za-z0-9_]{30,}"
        r"|AIza[A-Za-z0-9_-]{35}"
        r"|sk_live_[A-Za-z0-9]{16,})\b"
    ),
    "PHONE": r"(?i)(?:tel:|(?<!\w)\+)\d(?:[\s().-]*\d){7,14}(?!\d)",
    "PERSONAL_PARAMETER": (
        r"(?i)[?&#;](?:email|e-mail|phone|mobile|telephone"
        r"|firstname|lastname|first_name|last_name|fullname"
        r"|birthdate|dob|ssn|passport|address)=[^&#;\s]+"
    ),
    "PAYMENT_PARAMETER": (
        r"(?i)[?&#;](?:card_number|cardnumber|creditcard"
        r"|cvv|cvc|iban)=[^&#;\s]+"
    ),
    "OPAQUE_PARAMETER": r"[?&][^=&\s]{1,60}=[A-Za-z0-9_-]{40,}(?=[&#;\s]|$)",
}
COMPILED = {name: re.compile(pattern) for name, pattern in PATTERNS.items()}


def detect_sensitive_patterns(url: str) -> tuple[str, ...]:
    """Return categories only; never visit URLs or expose matched values."""
    decoded = unquote(url)
    variants = {url, decoded, unquote(decoded)}
    return tuple(
        name
        for name, pattern in COMPILED.items()
        if any(pattern.search(value) for value in variants)
    )


def filter_sensitive_urls(frame: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int]]:
    """Remove every detected URL without changing the order or split of survivors."""
    counts: Counter[str] = Counter()
    keep = []
    for url in frame["URL"]:
        detected = detect_sensitive_patterns(url)
        counts.update(detected)
        keep.append(not detected)
    return frame.loc[keep].reset_index(drop=True), {name: counts[name] for name in PATTERNS}
