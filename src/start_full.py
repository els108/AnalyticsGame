"""Install the published Iceberg snapshot and launch the full Compose stack."""
import argparse
import hashlib
from http.client import IncompleteRead
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import time
from urllib.request import Request, urlopen
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / "data" / "generated"
RELEASES = "https://github.com/els108/AnalyticsGame/releases/download/"
BASE_TAG = "v1.1.0-full"
TAG = "v1.2.0-java"
MIN_BYTES = 10_000_000_000
EXPECTED_BYTES = 10_079_052_546
EXPECTED_EVENTS = 68_066_206
USER_AGENT = {"User-Agent": "AnalyticsGame full snapshot installer"}


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def local_snapshot_ready(bundle, expected_bytes=EXPECTED_BYTES, expected_events=EXPECTED_EVENTS):
    try:
        meta = load_json(bundle / "results/snapshot.json")["meta"]
        catalog = load_json(bundle / "catalog.json")
        if (meta["database_bytes"] != expected_bytes
                or meta["counts"]["fact_events"] != expected_events or len(catalog) != 8):
            return False
        for uri in catalog.values():
            if not uri.startswith("s3://warehouse/shooter/"):
                return False
            if not (bundle / "warehouse" / uri.removeprefix("s3://warehouse/")).is_file():
                return False
        return sum(path.stat().st_size for path in (bundle / "warehouse").rglob("*.parquet")) == expected_bytes
    except (OSError, ValueError, KeyError, TypeError):
        return False


def fetch(asset, tag=TAG):
    return urlopen(Request(f"{RELEASES}{tag}/{asset}", headers=USER_AGENT), timeout=120)


def download(part, destination):
    for attempt in range(3):
        try:
            checksum = hashlib.sha256()
            with fetch(part["name"], part["tag"]) as response, destination.open("wb") as stream:
                while block := response.read(1024 * 1024):
                    checksum.update(block)
                    stream.write(block)
            if destination.stat().st_size != part["bytes"] or checksum.hexdigest() != part["sha256"]:
                raise ValueError(f"Size or SHA-256 mismatch: {part['name']}")
            return
        except (OSError, ValueError, IncompleteRead):
            destination.unlink(missing_ok=True)
            if attempt == 2:
                raise
            time.sleep(2**attempt)


def install_part(archive, bundle):
    with ZipFile(archive) as source:
        for member in source.infolist():
            name = PurePosixPath(member.filename)
            if (member.is_dir() or name.is_absolute() or ".." in name.parts
                    or any(":" in p or "\\" in p for p in name.parts)
                    or name.parts[0] not in {"catalog.json", "warehouse", "results"}):
                raise ValueError(f"Unexpected archive entry: {member.filename}")
            target = bundle.joinpath(*name.parts)
            if not target.resolve().is_relative_to(bundle.resolve()):
                raise ValueError(f"Archive entry points outside the dataset: {member.filename}")
            target.parent.mkdir(parents=True, exist_ok=True)
            pending = target.with_name(target.name + ".pending")
            with source.open(member) as unpacked, pending.open("wb") as stream:
                shutil.copyfileobj(unpacked, stream, length=1024 * 1024)
            pending.replace(target)


def save_progress(state_path, completed):
    pending_state = state_path.with_suffix(".pending")
    pending_state.write_text(json.dumps(completed), encoding="utf-8")
    pending_state.replace(state_path)


def restore():
    state_path = BUNDLE / ".release-progress.json"
    completed = load_json(state_path) if state_path.exists() else {}
    if local_snapshot_ready(BUNDLE) and (not state_path.exists() or completed.get("_release") == TAG):
        print("Полный набор уже на диске.")
        return
    with fetch("dataset-manifest.json") as response:
        manifest = json.load(response)
    if (manifest["format"] != 2 or manifest["tag"] != TAG
            or manifest["parquet_bytes"] != EXPECTED_BYTES or manifest["events"] != EXPECTED_EVENTS):
        raise ValueError("The release manifest does not describe the expected snapshot")
    old_snapshot = local_snapshot_ready(BUNDLE, 9_141_628_639, 61_776_143)
    BUNDLE.mkdir(parents=True, exist_ok=True)
    if not state_path.exists() and not old_snapshot and any(BUNDLE.iterdir()):
        raise RuntimeError(f"Another dataset exists in {BUNDLE}; use a fresh checkout for this release")
    for part in manifest["parts"]:
        name, tag = part["name"], part["tag"]
        if tag not in {BASE_TAG, TAG} or not re.fullmatch(r"shooter-data-\d{2}\.zip", name):
            raise ValueError(f"Unexpected release asset: {tag}/{name}")
        # Adopt the base assets of an earlier completed install without downloading them again.
        if tag == BASE_TAG and (old_snapshot or completed.get(name) == part["sha256"]):
            completed[f"{tag}/{name}"] = part["sha256"]
    save_progress(state_path, completed)

    pending_archive = BUNDLE / ".part.zip"
    for part in manifest["parts"]:
        name, tag = part["name"], part["tag"]
        key = f"{tag}/{name}"
        if completed.get(key) == part["sha256"]:
            continue
        print(f"Скачиваю {key} ({part['bytes'] / 1024**2:.0f} МиБ)", flush=True)
        download(part, pending_archive)
        install_part(pending_archive, BUNDLE)
        pending_archive.unlink()
        completed[key] = part["sha256"]
        save_progress(state_path, completed)
    if not local_snapshot_ready(BUNDLE):
        raise RuntimeError("The installed Iceberg snapshot is incomplete")
    completed["_release"] = TAG
    save_progress(state_path, completed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download-only", action="store_true", help="Install data without Docker")
    parser.add_argument("--analytics", choices=("all", "aggregate", "metrics", "validate", "inspect", "explain"),
                        help="Run the Java analytics application after starting Docker")
    args = parser.parse_args()
    if args.analytics and args.download_only:
        parser.error("--download-only and --analytics are mutually exclusive")
    restore()
    if not args.download_only:
        env = os.environ | {
            "LAKE_BUNDLE": "./data/generated",
            "LAKE_REPORTS": "./data/generated/results",
            "LAKE_MIN_BYTES": str(MIN_BYTES),
            "LAKE_DATASET_VERSION": TAG,
        }
        dotenv = ROOT / ".env"
        has_project = dotenv.exists() and re.search(
            r"(?m)^\s*COMPOSE_PROJECT_NAME\s*=", dotenv.read_text(encoding="utf-8")
        )
        if not has_project:
            env.setdefault("COMPOSE_PROJECT_NAME", "shooter-full")
        subprocess.run(["docker", "compose", "up", "-d", "--wait", "--wait-timeout", "900"],
                       cwd=ROOT, env=env, check=True)
        print(f"Дашборд: http://localhost:{env.get('LAKE_DASHBOARD_PORT', '8000')}", flush=True)
        if args.analytics:
            subprocess.run(["docker", "compose", "build", "analytics"],
                           cwd=ROOT, env=env, check=True)
            subprocess.run(["docker", "compose", "run", "--no-deps", "--rm", "analytics", args.analytics],
                           cwd=ROOT, env=env, check=True)


if __name__ == "__main__":
    main()
