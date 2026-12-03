
from urllib.parse import urlsplit
from ipaddress import ip_address
import pandas as pd


FEATURE_COLUMNS = [
    "url_length",
    "domain_length",
    "is_domain_ip",
    "tld_length",
    "num_subdomains",
    "num_letters",
    "num_digits",
    "num_equals",
    "num_question_marks",
    "num_ampersands",
    "is_https",
]


def extract_features(url: str) -> pd.DataFrame:
    """
    Extrait les caractéristiques calculables directement depuis une URL.
    Retourne un DataFrame compatible avec scikit-learn.
    """

    parsed_url = urlsplit(url)
    domain = parsed_url.hostname or ""

    # Vérifier si le domaine est une adresse IP
    try:
        ip_address(domain)
        is_domain_ip = 1
    except ValueError:
        is_domain_ip = 0

    # Récupérer le TLD
    domain_parts = domain.split(".") if domain else []
    tld = domain_parts[-1] if domain_parts else ""

    # Nombre de sous-domaines (approximation)
    num_subdomains = max(len(domain_parts) - 2, 0)

    features = {
        "url_length": len(url),
        "domain_length": len(domain),
        "is_domain_ip": is_domain_ip,
        "tld_length": len(tld),
        "num_subdomains": num_subdomains,
        "num_letters": sum(char.isalpha() for char in url),
        "num_digits": sum(char.isdigit() for char in url),
        "num_equals": url.count("="),
        "num_question_marks": url.count("?"),
        "num_ampersands": url.count("&"),
        "is_https": int(parsed_url.scheme.lower() == "https"),
    }

    return pd.DataFrame(
        [features],
        columns=FEATURE_COLUMNS
    )
