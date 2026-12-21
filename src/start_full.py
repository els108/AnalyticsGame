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
RELEASE = "https://github.com/els108/AnalyticsGame/releases/download/v1.1.0-full/"
EXPECTED_BYTES = 9_141_628_639
EXPECTED_EVENTS = 61_776_143
USER_AGENT = {"User-Agent": "AnalyticsGame full snapshot installer"}


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def local_snapshot_ready(bundle):
    try:
        meta = load_json(bundle / "results/snapshot.json")["meta"]
        catalog = load_json(bundle / "catalog.json")
        if (meta["database_bytes"] != EXPECTED_BYTES
                or meta["counts"]["fact_events"] != EXPECTED_EVENTS or len(catalog) != 8):
            return False
        for uri in catalog.values():
            if not uri.startswith("s3://warehouse/shooter/"):
                return False
            if not (bundle / "warehouse" / uri.removeprefix("s3://warehouse/")).is_file():
                return False
        return sum(path.stat().st_size for path in (bundle / "warehouse").rglob("*.parquet")) == EXPECTED_BYTES
    except (OSError, ValueError, KeyError, TypeError):
        return False


def fetch(asset):
    return urlopen(Request(RELEASE + asset, headers=USER_AGENT), timeout=120)


def download(part, destination):
    for attempt in range(3):
        try:
            checksum = hashlib.sha256()
            with fetch(part["name"]) as response, destination.open("wb") as stream:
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


def restore():
    state_path = BUNDLE / ".release-progress.json"
    completed = load_json(state_path) if state_path.exists() else {}
    if local_snapshot_ready(BUNDLE) and (not state_path.exists() or completed.get("_complete")):
        print("Полный набор уже на диске.")
        return
    with fetch("dataset-manifest.json") as response:
        manifest = json.load(response)
    if (manifest["format"] != 1 or manifest["tag"] != "v1.1.0-full"
            or manifest["parquet_bytes"] != EXPECTED_BYTES or manifest["events"] != EXPECTED_EVENTS):
        raise ValueError("The release manifest does not describe the expected snapshot")
    BUNDLE.mkdir(parents=True, exist_ok=True)
    if not state_path.exists() and any(BUNDLE.iterdir()):
        raise RuntimeError(f"Another dataset exists in {BUNDLE}; use a fresh checkout for this release")
    if not state_path.exists():
        state_path.write_text("{}", encoding="utf-8")
    pending_archive = BUNDLE / ".part.zip"
    for part in manifest["parts"]:
        name = part["name"]
        if not re.fullmatch(r"shooter-data-\d{2}\.zip", name):
            raise ValueError(f"Unexpected release asset name: {name}")
        if completed.get(name) == part["sha256"]:
            continue
        print(f"Скачиваю {name} ({part['bytes'] / 1024**2:.0f} МиБ)", flush=True)
        download(part, pending_archive)
        install_part(pending_archive, BUNDLE)
        pending_archive.unlink()
        completed[name] = part["sha256"]
        pending_state = state_path.with_suffix(".pending")
        pending_state.write_text(json.dumps(completed), encoding="utf-8")
        pending_state.replace(state_path)
    if not local_snapshot_ready(BUNDLE):
        raise RuntimeError("The installed Iceberg snapshot is incomplete")
    completed["_complete"] = True
    pending_state = state_path.with_suffix(".pending")
    pending_state.write_text(json.dumps(completed), encoding="utf-8")
    pending_state.replace(state_path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download-only", action="store_true", help="Install data without Docker")
    args = parser.parse_args()
    restore()
    if not args.download_only:
        env = os.environ | {
            "LAKE_BUNDLE": "./data/generated",
            "LAKE_REPORTS": "./data/generated/results",
        }
        dotenv = ROOT / ".env"
        has_project = dotenv.exists() and re.search(
            r"(?m)^\s*COMPOSE_PROJECT_NAME\s*=", dotenv.read_text(encoding="utf-8")
        )
        if not has_project:
            env.setdefault("COMPOSE_PROJECT_NAME", "shooter-full")
        subprocess.run(["docker", "compose", "up", "-d", "--wait", "--wait-timeout", "900"],
                       cwd=ROOT, env=env, check=True)
        print(f"Дашборд: http://localhost:{env.get('LAKE_DASHBOARD_PORT', '8000')}")


if __name__ == "__main__":
    main()
