"""Parite numerique avec les fonctions de reference du notebook TICKET-53.

Seules les trois fonctions et deux constantes lexicales plus SUSPICIOUS sont
chargees du notebook versionne ; aucune cellule de donnees n'est executee.
"""

from __future__ import annotations

import ast
import ipaddress
import json
import math
import random
import re
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

import tldextract

from phishing_detection.features import FEATURE_NAMES, compute_features


def test_parity_with_ticket53_notebook() -> None:
    path = Path(__file__).resolve().parents[1] / "notebooks/03_eda_bias_correction.ipynb"
    notebook = json.loads(path.read_text(encoding="utf-8"))
    function_names = {"parse_url", "host_info", "compute_candidates"}
    constant_names = {"SUSPICIOUS", "SCHEME", "ENCODED"}
    nodes: list[ast.stmt] = []
    found = set()
    for cell in notebook["cells"]:
        if cell["cell_type"] != "code":
            continue
        for node in ast.parse("".join(cell["source"])).body:
            if isinstance(node, ast.FunctionDef) and node.name in function_names:
                nodes.append(node)
                found.add(node.name)
            elif isinstance(node, ast.Assign) and len(node.targets) == 1:
                target = node.targets[0]
                if isinstance(target, ast.Name) and target.id in constant_names:
                    nodes.append(node)
                    found.add(target.id)
    assert found == function_names | constant_names
    scope = {
        "ipaddress": ipaddress,
        "math": math,
        "re": re,
        "Counter": Counter,
        "urlsplit": urlsplit,
        "PSL": tldextract.TLDExtract(
            suffix_list_urls=(),
            cache_dir=None,
            fallback_to_snapshot=True,
            include_psl_private_domains=True,
        ),
    }
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), "exec"), scope)
    reference = scope["compute_candidates"]
    examples = [
        "",
        "https://example.com",
        "HTTPS://example.com",
        "//example.com",
        "a.b.example.co.uk",
        "a.b.github.io",
        "a.b.example.invalid",
        "http://192.0.2.1:8080/",
        "http://[::1]:8080/",
        "https://[bad",
        "https://bad host.com/?q=x y",
        "https://example.com:bad/?x=%2F",
        "https://école.fr/LOGIN/ſupport",
        "https://example.com/a\tb?x=2\n3",
        "https://a..com",
        "https://-bad.com",
        "https://example.com/" + "x" * 100_000,
        "a²٢-Ⅳ.é",
        "https://example.com/verify/VERIFY/login#bank",
    ]
    rng = random.Random(42)
    alphabet = "abcABC012-._/%?&= #é²٢ſ"
    for _ in range(500):
        prefix = rng.choice(["https://example.com/", "a.b.example.co.uk/", "//", ""])
        tail = "".join(rng.choices(alphabet, k=rng.randrange(100)))
        examples.append(prefix + tail)
    for index, url in enumerate(examples):
        expected = reference(url)
        actual = compute_features(url)
        assert list(actual) == FEATURE_NAMES
        assert actual == {name: expected[name] for name in FEATURE_NAMES}, index
