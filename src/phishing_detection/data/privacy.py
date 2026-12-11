"""Frozen, offline URL pattern screening used by the TICKET-53 dataset revision."""

import re
from collections import Counter
from urllib.parse import unquote, urlsplit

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
# Masquage avant stockage (TICKET-92, RGPD). Le filtre du dataset ci-dessus (PATTERNS,
# detect_sensitive_patterns) ne change pas : le hash du dataset v1.1 reste reproductible.
# Le masquage est plus large que la détection : il couvre aussi des paramètres
# d'identité (name, customer_id...) et des jetons dans le chemin (/reset/<jeton>).
# ---------------------------------------------------------------------------

MASK = "***"

_SENSITIVE_KEYS = (
    # mots de passe, jetons, clés (mêmes noms que PASSWORD, TOKEN, API_KEY)
    r"password|passwd|pwd|pass|motdepasse"
    r"|access_token|refresh_token|auth_token|id_token|token|sessionid|session_id|sid|jwt|auth"
    r"|secret|client_secret|code|otp|key"
    r"|api_key|apikey|access_key|secret_key|private_key|aws_access_key_id|aws_secret_access_key"
    # données personnelles (PERSONAL_PARAMETER, PAYMENT_PARAMETER) + identité
    r"|email|e-mail|mail|phone|mobile|telephone|tel"
    r"|firstname|lastname|first_name|last_name|fullname|name|nom|prenom|username|user|login"
    r"|birthdate|dob|ssn|passport|address|adresse"
    r"|user_id|userid|uid|customer_id|customerid|client_id|clientid|account|account_id|accountid"
    r"|card_number|cardnumber|creditcard|cvv|cvc|iban"
)
# Segments de chemin suivis d'un jeton (8 caractères ou plus, avec un chiffre) : /reset/<jeton>...
_TOKEN_PATH = (
    r"reset|reset-password|reset_password|password-reset|token|activate|activation"
    r"|confirm|confirmation|verify|verification|invite|invitation|unsubscribe|magic-link"
)
_MASKS = (
    # paramètre sensible : on garde le nom, on masque toute la valeur (espaces compris)
    (re.compile(rf"(?i)([?&#;](?:{_SENSITIVE_KEYS})=)[^&#;]+"), rf"\g<1>{MASK}"),
    # identifiants dans l'URL : https://user:mdp@site -> https://***@site
    (re.compile(r"(?i)^((?:[a-z][a-z0-9+.-]*:)?//)[^/@\s]+:[^/@\s]+@"), rf"\g<1>{MASK}@"),
    # jeton dans le chemin : /reset/FakeToken123 -> /reset/***
    (re.compile(rf"(?i)(/(?:{_TOKEN_PATH})/)(?=[^/?#\s]*\d)[^/?#\s]{{8,}}"), rf"\g<1>{MASK}"),
    # paramètre à valeur longue et opaque (souvent un jeton)
    (re.compile(r"([?&][^=&\s]{1,60}=)[A-Za-z0-9_-]{40,}(?=[&#;\s]|$)"), rf"\g<1>{MASK}"),
    (re.compile(PATTERNS["EMAIL"]), MASK),
    (re.compile(PATTERNS["JWT"]), MASK),
    (re.compile(PATTERNS["KNOWN_SECRET_FORMAT"]), MASK),
    (re.compile(PATTERNS["PHONE"]), MASK),
)
_SCHEME = re.compile(r"^[a-z][a-z0-9+.-]*$", re.IGNORECASE)
_HOST = re.compile(r"^[a-z0-9.-]+(?::\d{1,5})?$", re.IGNORECASE)


def _still_sensitive(url: str) -> bool:
    # « ?email=*** » est déjà masqué : on ne le compte pas comme une donnée restante.
    return bool(detect_sensitive_patterns(url.replace(f"={MASK}", "=")))


def _origin(url: str) -> str:
    """Schéma + hôte, seulement s'ils sont propres (lettres, chiffres, points, tirets, port)."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return ""
    if not (_SCHEME.match(parts.scheme) and _HOST.match(parts.netloc)):
        return ""
    return f"{parts.scheme}://{parts.netloc}"


def mask_url(url: str) -> str:
    """Remplace par *** les données personnelles et secrets d'une URL, sans la visiter.

    Trois niveaux :
    1. masquage ciblé des valeurs (``?email=***``, ``/reset/***``, ``https://***@site``) ;
    2. si une donnée reste détectable (ex. encodée en %40) : schéma + hôte propre + ``/***`` ;
    3. si même l'hôte est suspect ou illisible : ``***`` seul.

    Le modèle prédit toujours sur l'URL complète : ce masquage ne sert qu'à ce qu'on
    enregistre et renvoie.
    """
    masked = url
    for pattern, replacement in _MASKS:
        masked = pattern.sub(replacement, masked)
    if not _still_sensitive(masked):
        return masked
    origin = _origin(masked)
    fallback = f"{origin}/{MASK}" if origin else MASK
    return MASK if _still_sensitive(fallback) else fallback
