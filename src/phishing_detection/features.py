"""Features lexicales URL v2, conformes au contrat C2 et au notebook TICKET-53.

v2 (TICKET-93) : is_https retirée. Dans nos sources, presque tous les sites légitimes sont
en https et la plupart des phishing en http, alors qu'en vrai beaucoup de phishing sont en
https : le modèle apprenait « https = site sûr ».
"""

from __future__ import annotations

import ipaddress
import math
import re
from collections import Counter
from urllib.parse import urlsplit

import tldextract

# Version du jeu de features (tag MLflow feature_version). À changer si la liste change.
FEATURE_VERSION = "v2"

FEATURE_NAMES: list[str] = [
    "url_length",
    "num_dots",
    "num_subdomains",
    "tld_length",
    "tld_is_com",
    "tld_is_two_letters",
    "query_length",
    "num_hyphens",
    "num_digits",
    "special_char_ratio",
    "url_entropy",
    "num_suspicious_words",
]

_SUSPICIOUS = (
    "login",
    "signin",
    "verify",
    "secure",
    "account",
    "update",
    "password",
    "confirm",
    "wallet",
    "payment",
    "support",
    "bank",
)
_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")
_DNS_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?")
_TWO_LETTERS = re.compile(r"[a-z]{2}")
_PSL = tldextract.TLDExtract(
    suffix_list_urls=(),
    cache_dir=None,
    fallback_to_snapshot=True,
    include_psl_private_domains=True,
)


def _parse_url(url: str) -> tuple[str, str]:
    """Retourne l'hôte brut normalisé pour le parsing, et la requête brute."""
    try:
        text = url if _SCHEME.match(url) or url.startswith("//") else "//" + url
        parts = urlsplit(text)
        host = (parts.hostname or "").lower().rstrip(".")
        if any(c.isspace() for c in host):
            host = ""
        return host, parts.query
    except (ValueError, UnicodeError):
        return "", ""


def _host_features(host: str) -> tuple[int, str]:
    """Retourne le nombre de sous-domaines et le dernier label DNS."""
    if not host:
        return 0, ""
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        return 0, ""

    try:
        ascii_host = host.encode("idna").decode("ascii").lower()
    except UnicodeError:
        return 0, ""
    labels = ascii_host.split(".")
    if not all(_DNS_LABEL.fullmatch(label) for label in labels):
        return 0, ""

    tld = labels[-1] if len(labels) > 1 else ""
    result = _PSL(ascii_host)
    if result.domain and result.suffix:
        count = len(result.subdomain.split(".")) if result.subdomain else 0
    else:
        count = max(len(labels) - 2, 0)
    return count, tld


def compute_features(url: str) -> dict[str, float]:
    """Calcule les 12 features C2 v2, sans réseau ni modification de l'URL brute.

    Les 10 compteurs/indicateurs sont des int ; les deux mesures continues
    sont des float. Un parsing invalide n'empêche pas les mesures lexicales.
    Les deux premières features conservent exactement les conventions v0.
    """
    host, query = _parse_url(url)
    subdomains, tld = _host_features(host)
    length = len(url)
    denom = max(length, 1)
    counts = Counter(url)
    digits = sum(n for char, n in counts.items() if char.isdigit())
    special = sum(n for char, n in counts.items() if not char.isalnum())
    entropy = -sum((n / denom) * math.log2(n / denom) for n in counts.values())
    folded = url.casefold()

    return {
        "url_length": length,
        "num_dots": counts["."],
        "num_subdomains": subdomains,
        "tld_length": len(tld),
        "tld_is_com": int(tld == "com"),
        "tld_is_two_letters": int(bool(_TWO_LETTERS.fullmatch(tld))),
        "query_length": len(query),
        "num_hyphens": counts["-"],
        "num_digits": digits,
        "special_char_ratio": special / denom,
        "url_entropy": float(entropy),
        "num_suspicious_words": sum(word in folded for word in _SUSPICIOUS),
    }
