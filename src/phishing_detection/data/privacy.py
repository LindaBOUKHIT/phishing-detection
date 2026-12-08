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


# ---------------------------------------------------------------------------
# Masquage avant stockage (TICKET-92, RGPD) : mêmes règles que le filtre du dataset,
# mais on remplace les valeurs par *** au lieu de supprimer l'URL.
# ---------------------------------------------------------------------------

MASK = "***"

_SENSITIVE_KEYS = (
    r"password|passwd|pwd|pass|motdepasse"
    r"|access_token|refresh_token|auth_token|id_token|token|sessionid|session_id|sid|jwt|auth"
    r"|secret|client_secret"
    r"|api_key|apikey|access_key|secret_key|private_key|aws_access_key_id|aws_secret_access_key"
    r"|email|e-mail|phone|mobile|telephone|firstname|lastname|first_name|last_name|fullname"
    r"|birthdate|dob|ssn|passport|address"
    r"|card_number|cardnumber|creditcard|cvv|cvc|iban"
)
_MASKS = (
    # paramètre sensible : on garde le nom, on masque la valeur
    (re.compile(rf"(?i)([?&#;](?:{_SENSITIVE_KEYS})=)[^&#;\s]+"), rf"\g<1>{MASK}"),
    # identifiants dans l'URL : https://user:mdp@site -> https://***@site
    (re.compile(r"(?i)^((?:[a-z][a-z0-9+.-]*:)?//)[^/@\s]+:[^/@\s]+@"), rf"\g<1>{MASK}@"),
    # paramètre à valeur longue et opaque (souvent un jeton)
    (re.compile(r"([?&][^=&\s]{1,60}=)[A-Za-z0-9_-]{40,}(?=[&#;\s]|$)"), rf"\g<1>{MASK}"),
    (re.compile(PATTERNS["EMAIL"]), MASK),
    (re.compile(PATTERNS["JWT"]), MASK),
    (re.compile(PATTERNS["KNOWN_SECRET_FORMAT"]), MASK),
    (re.compile(PATTERNS["PHONE"]), MASK),
)
_ORIGIN = re.compile(r"^(?:[a-z][a-z0-9+.-]*:)?//[^/?#\s]*", re.IGNORECASE)


def mask_url(url: str) -> str:
    """Remplace par *** les données personnelles et secrets d'une URL, sans la visiter.

    Si une donnée reste détectable après masquage (ex. encodée en %40), on ne garde que
    le début de l'URL (schéma + hôte), suivi de /***. Le modèle, lui, prédit toujours
    sur l'URL complète : ce masquage ne sert qu'à ce qu'on enregistre et renvoie.
    """
    masked = url
    for pattern, replacement in _MASKS:
        masked = pattern.sub(replacement, masked)
    # « ?email=*** » est déjà masqué : on ne le compte pas comme une donnée restante.
    if detect_sensitive_patterns(masked.replace(f"={MASK}", "=")):
        origin = _ORIGIN.match(masked)
        masked = f"{origin.group(0) if origin else ''}/{MASK}"
    return masked
