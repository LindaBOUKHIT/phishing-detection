"""Rebuild the frozen TICKET-53 pool from verified local source CSVs."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import ipaddress
import json
import re
import sys
from dataclasses import replace
from functools import lru_cache
from importlib.metadata import version
from pathlib import Path
from urllib.parse import urlsplit

import numpy as np
import pandas as pd
from sklearn.model_selection import GroupShuffleSplit

from . import (
    DataPipelineError,
    DatasetIntegrityError,
    DatasetValidationError,
    get_s3_client,
    load_data_config,
    put_s3_object,
    read_s3_object,
    sha256_bytes,
)
from .loader import parse_csv_payload, validate_dataset
from .privacy import filter_sensitive_urls
from .upload import upload_csv_payload

RELEASE_SHA256 = "41683bbdac48fe7c131a42d73fdc7272c75c82cb51bc7566180945a8532b3eae"
EXPECTED_REMOVED = 3_271
EXPECTED_DETECTIONS = {
    "EMAIL": 1202,
    "PASSWORD": 21,
    "TOKEN": 220,
    "API_KEY": 0,
    "URL_CREDENTIALS": 6,
    "JWT": 0,
    "KNOWN_SECRET_FORMAT": 0,
    "PHONE": 4,
    "PERSONAL_PARAMETER": 248,
    "PAYMENT_PARAMETER": 0,
    "OPAQUE_PARAMETER": 1853,
}
SEED = 42
TEST_SIZE = 0.2
COLUMNS = ["URL", "label", "source", "group", "split"]
SOURCES = {
    "PhiUSIIL": (
        "PhiUSIIL_Phishing_URL_Dataset.csv",
        "a236549cd369cd80bd478ff8e1779cbf44c58d5c3f79f7a51a1adbed7d06d1c6",
    ),
    "ISCX": (
        "external/iscx_benign.csv",
        "07cd35b469ad2c1cbe8c4a56c59e76560b6253978e8e625e90286ff0f6bc18b2",
    ),
    "OWS": (
        "external/OWS_URL_DS.csv",
        "038a54f695bb9c9aaf6c9d9ac1912484547ba3de7a6d0d392f1531ab69eb2b69",
    ),
    "LegitPhish": (
        "external/url_features_extracted1.csv",
        "8685e7901c3b4e73eb43c106cb166cc932dd14f76960a032c713c2c32f09dbcd",
    ),
}
CAPS = {"OWS": {0: 26_213, 1: 50_000}, "LegitPhish": {0: 30_000, 1: 30_000}}
REFERENCE_SHA256 = "22abece4c19a0b983e17f2a016f8fa8dab9d9c504dbbeb85430f5e41abb4cd13"
REFERENCE_PACKAGES = {
    "numpy": "2.5.5",
    "pandas": "3.1.2",
    "scikit-learn": "1.9.1",
    "tldextract": "5.4.0",
}
ORIGINAL_SPLITS = {
    "train": (141812, "69677ca000cd7dc1ac8c3e5d69ed98bfd1cb8dc9e26eb05a7dcda663ecfe6b5e"),
    "validation": (46556, "e07dbfdac3bf8441a0393ecca82eedf341b27b012aa0cb67f7c790fb12d4a876"),
    "test": (47002, "88b4880232eb8f89de463a35a07014286065c92d210b79ed2c72255100c875cc"),
}
SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")


def file_sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


@lru_cache(maxsize=1)
def _psl():
    import tldextract

    if version("tldextract") != "5.4.0":
        raise DatasetIntegrityError("Le snapshot PSL exige tldextract==5.4.0")
    return tldextract.TLDExtract(
        suffix_list_urls=(),
        cache_dir=None,
        fallback_to_snapshot=True,
        include_psl_private_domains=True,
    )


def group_key(raw_url: str) -> str:
    """Frozen grouping rule from notebook 03 (including private PSL suffixes)."""
    try:
        text = raw_url if SCHEME.match(raw_url) or raw_url.startswith("//") else "//" + raw_url
        host = (urlsplit(text).hostname or "").lower().rstrip(".")
        if not host or any(c.isspace() for c in host):
            return "invalid-host"
    except (ValueError, UnicodeError):
        return "invalid-host"
    try:
        return "ip:" + ipaddress.ip_address(host).compressed
    except ValueError:
        pass
    try:
        labels = host.encode("idna").decode("ascii").lower().split(".")
    except UnicodeError:
        return "invalid-host"
    if not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?", item) for item in labels):
        return "invalid-host"
    result = _psl()(".".join(labels))
    domain = (
        result.domain + "." + result.suffix
        if result.domain and result.suffix
        else ".".join(labels[-2:])
    )
    return "host:" + domain


def prepare_sources(raw_sources: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Preserve notebook priority, exact conflicts, and source/class sampling."""
    clean_sources = []
    for name in SOURCES:
        df = raw_sources[name]
        valid = df["URL"].notna() & df["label"].isin([0, 1]) & df["URL"].str.strip().ne("")
        clean = df.loc[valid, ["URL", "label"]].copy()
        clean["label"] = clean["label"].astype(int)
        clean["source"] = name
        clean_sources.append(clean.drop_duplicates(["URL", "label"]))
    all_rows = pd.concat(clean_sources, ignore_index=True)
    conflicts = all_rows.groupby("URL", sort=False)["label"].nunique()
    conflicts = set(conflicts[conflicts.gt(1)].index)
    all_rows = all_rows.loc[~all_rows["URL"].isin(conflicts)].drop_duplicates("URL").copy()
    parts = []
    for (name, label), rows in all_rows.groupby(["source", "label"], sort=True):
        cap = CAPS.get(name, {}).get(label, len(rows))
        parts.append(rows.sample(n=cap, random_state=SEED) if len(rows) > cap else rows)
    return pd.concat(parts, ignore_index=True)


def assign_splits(
    frame: pd.DataFrame, phi: pd.DataFrame, *, check_original: bool = True
) -> pd.DataFrame:
    """Anchor groups to the original PhiUSIIL split; hash new groups."""
    phi_groups = phi["URL"].map(group_key).to_numpy()
    idx = np.arange(len(phi))
    dev, test = next(
        GroupShuffleSplit(n_splits=1, test_size=TEST_SIZE, random_state=SEED).split(
            idx, groups=phi_groups
        )
    )
    tr, va = next(
        GroupShuffleSplit(
            n_splits=1, test_size=min(TEST_SIZE / (1 - TEST_SIZE), 0.5), random_state=SEED + 1
        ).split(dev, groups=phi_groups[dev])
    )
    original = {"train": dev[tr], "validation": dev[va], "test": test}
    assignment = {group: name for name, ids in original.items() for group in phi_groups[ids]}
    if len(assignment) != len(set(phi_groups)):
        raise DatasetValidationError("Partitionnement initial incomplet")
    for name, ids in original.items():
        digest = sha256_bytes(np.sort(phi.index.to_numpy()[ids]).astype("<i8").tobytes())
        if check_original and (len(ids), digest) != ORIGINAL_SPLITS[name]:
            raise DatasetIntegrityError(f"Partition initiale différente de l’EDA: {name}")
        print(f"PhiUSIIL {name}: {len(ids)} / {digest}")

    def assign(group: str) -> str:
        if group in assignment:
            return assignment[group]
        h = hashlib.sha256(f"{SEED}:{group}".encode()).digest()
        r = int.from_bytes(h[:8], "big") / 2**64
        return "test" if r < TEST_SIZE else ("validation" if r < 2 * TEST_SIZE else "train")

    frame = frame.copy()
    frame["group"] = frame["URL"].map(group_key)
    frame["split"] = frame["group"].map(assign)
    return frame[COLUMNS]


def rebuild(data_dir: Path) -> tuple[pd.DataFrame, dict[str, str]]:
    paths = {name: data_dir / item[0] for name, item in SOURCES.items()}
    hashes = {name: file_sha256(path) for name, path in paths.items()}
    for name, (_, expected) in SOURCES.items():
        if hashes[name] != expected:
            raise DatasetIntegrityError(f"SHA-256 source incorrect: {name}")
    phi = pd.read_csv(paths["PhiUSIIL"], usecols=["URL", "label"], low_memory=False)
    validate_dataset(phi, config=load_data_config())
    if phi.groupby("URL")["label"].nunique().gt(1).any():
        raise DatasetValidationError("Contradictions dans PhiUSIIL")
    phi = phi.drop_duplicates("URL").copy()
    iscx = pd.read_csv(paths["ISCX"], header=None, names=["URL"], dtype={"URL": str})
    iscx["label"] = 1
    if len(iscx) != 35_378:
        raise DatasetValidationError("Effectif ISCX inattendu")
    ows = pd.read_csv(paths["OWS"], usecols=["url", "label", "sublabel"])
    ben = ows["label"].eq("Benign")
    phish = ows["label"].eq("Malicious") & ows["sublabel"].eq("Phishing")
    ows = ows.loc[ben | phish, ["url", "label"]].rename(columns={"url": "URL"})
    ows["label"] = ows["label"].eq("Benign").astype(int)
    legit = pd.read_csv(paths["LegitPhish"], usecols=["URL", "ClassLabel"]).rename(
        columns={"ClassLabel": "label"}
    )
    frame = prepare_sources({"PhiUSIIL": phi, "ISCX": iscx, "OWS": ows, "LegitPhish": legit})
    return assign_splits(frame, phi), hashes


def canonical_payload(frame: pd.DataFrame) -> tuple[bytes, str]:
    """Canonical LF CSV matching the first privacy-filter export; gzip without time/name."""
    buffer = io.BytesIO()
    with gzip.GzipFile(filename="", fileobj=buffer, mode="wb", mtime=0) as stream:
        with io.TextIOWrapper(stream, encoding="utf-8", newline="") as text:
            writer = csv.writer(text, lineterminator="\n")
            writer.writerow(frame.columns)
            writer.writerows(frame.itertuples(index=False, name=None))
    payload = buffer.getvalue()
    return payload, sha256_bytes(gzip.decompress(payload))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--reference", type=Path, help="Original EDA partitions gzip")
    parser.add_argument("--publish", action="store_true", help="Explicit S3 upload")
    parser.add_argument("--confirm-redistribution", action="store_true")
    args = parser.parse_args(argv)
    if args.publish and (not args.confirm_redistribution or args.reference is None):
        parser.error("Publication: --reference et --confirm-redistribution obligatoires")
    try:
        if args.reference is not None and file_sha256(args.reference) != REFERENCE_SHA256:
            raise DatasetIntegrityError("L'empreinte de la référence EDA est incorrecte")
        packages = {name: version(name) for name in REFERENCE_PACKAGES}
        if packages != REFERENCE_PACKAGES:
            raise DatasetIntegrityError(
                f"Versions attendues: {REFERENCE_PACKAGES}; reçues: {packages}"
            )
        config = load_data_config(dataset_version="v1")
        frame, hashes = rebuild(args.data_dir)
        base_config = replace(
            config,
            expected_row_count=377_088,
            expected_label_counts={0: 156415, 1: 220673},
            expected_split_counts={"train": 225613, "validation": 77750, "test": 73725},
            expected_source_counts={
                "PhiUSIIL": 235287,
                "ISCX": 35378,
                "OWS": 75978,
                "LegitPhish": 30445,
            },
        )
        validate_dataset(frame, base_config)
        if args.reference is not None:
            reference = pd.read_csv(args.reference, compression="gzip", low_memory=False)
            pd.testing.assert_frame_equal(frame, reference, check_dtype=False)
        # Apply the exact offline audit only after recreating historical partitions.
        original_rows = len(frame)
        frame, detections = filter_sensitive_urls(frame)
        if original_rows - len(frame) != EXPECTED_REMOVED or detections != EXPECTED_DETECTIONS:
            raise DatasetIntegrityError("Filtrage différent de l'audit de référence")
        validate_dataset(frame, config)
        _, residual = filter_sensitive_urls(frame)
        if any(residual.values()):
            raise DatasetIntegrityError("Motifs résiduels après filtrage")
        payload, csv_hash = canonical_payload(frame)
        pd.testing.assert_frame_equal(frame, parse_csv_payload(payload, config), check_dtype=False)
        digest = sha256_bytes(payload)
        if args.publish and digest != RELEASE_SHA256:
            raise DatasetIntegrityError("Empreinte gzip différente de la release validée")
        if args.out.exists() and any(args.out.iterdir()):
            raise DatasetIntegrityError("Dossier de sortie non vide: choisir un nouveau dossier")
        metadata = {
            "dataset_version": "v1",
            "dataset_release": "v1.1.0",
            "privacy_filter": {
                "policy": "remove_all_flagged_urls_v1",
                "original_rows": original_rows,
                "removed_rows": original_rows - len(frame),
                "detections_before": detections,
                "detections_after": residual,
                "privacy_certified": False,
            },
            "release_gzip_sha256": RELEASE_SHA256,
            "release_gzip_matches": digest == RELEASE_SHA256,
            "seed": SEED,
            "test_size": TEST_SIZE,
            "caps": CAPS,
            "sources": {
                name: {"path": SOURCES[name][0], "sha256": h} for name, h in hashes.items()
            },
            "eda_reference_sha256": REFERENCE_SHA256,
            "eda_reference_rows_equal": True if args.reference is not None else None,
            "sha256": digest,
            "csv_sha256": csv_hash,
            "row_count": len(frame),
            "label_counts": {str(k): int(v) for k, v in frame["label"].value_counts().items()},
            "split_counts": frame["split"].value_counts().to_dict(),
            "source_counts": frame["source"].value_counts().to_dict(),
            "packages": packages,
            "python": sys.version.split()[0],
        }
        manifest = (
            json.dumps(metadata, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
        ).encode("utf-8")
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "partitions.csv.gz").write_bytes(payload)
        (args.out / "partitions.csv.gz.sha256").write_text(digest, encoding="ascii")
        (args.out / "manifest.json").write_bytes(manifest)
        print(f"Reconstruction validée: {len(frame)} lignes, SHA-256 {digest}")
        if args.reference is not None:
            print("Pool historique identique à la référence EDA avant filtrage.")
        print(f"Filtrage: {original_rows - len(frame)} URL retirées, zéro détection résiduelle.")
        print(f"SHA gzip identique à la release: {digest == RELEASE_SHA256}")
        if args.publish:
            license_path = Path(__file__).resolve().parents[3] / "docs/dataset_licenses.md"
            license_bytes = license_path.read_bytes()
            client = get_s3_client(config)
            upload_csv_payload(payload, s3_client=client, config=config, progress=print)
            prefix = config.raw_key.rsplit("/", 1)[0]
            for filename, content, mime in (
                ("manifest.json", manifest, "application/json"),
                ("LICENSES.md", license_bytes, "text/markdown"),
            ):
                key = f"{prefix}/{filename}"
                put_s3_object(client, config.bucket, key, content, mime)
                if read_s3_object(client, config.bucket, key) != content:
                    raise DatasetIntegrityError(f"Vérification S3 échouée: {key}")
            print(f"Publié dans s3://{config.bucket}/{prefix}/")
    except (OSError, ValueError, AssertionError, DataPipelineError, ImportError) as exc:
        # Avoid dumping raw potentially malicious URLs on frame comparison failure.
        detail = "Référence EDA différente" if isinstance(exc, AssertionError) else str(exc)
        print(f"Erreur: {detail}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
