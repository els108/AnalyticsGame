"""Recreate ephemeral catalog entries from the bundled Iceberg metadata."""
import json
import sys
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

REST = "http://iceberg-rest:8181/v1"
NAMESPACE = "/namespaces/shooter"
TABLES = {
    "dim_users", "dim_calendar", "fact_sessions", "fact_events", "fact_matches",
    "fact_match_players", "fact_payments", "agg_user_daily",
}


def request(path, body=None, conflict_ok=False):
    data = None if body is None else json.dumps(body).encode()
    try:
        req = Request(REST + path, data=data, headers={"Content-Type": "application/json"})
        with urlopen(req, timeout=3) as response:
            payload = response.read()
            return json.loads(payload) if payload else None
    except HTTPError as error:
        if error.code == 409 and conflict_ok:
            return None
        detail = json.load(error).get("error", {}).get("message", error.reason)
        raise RuntimeError(f"{path}: {error.code} {detail}") from error


def ready():
    try:
        registered = request(NAMESPACE + "/tables")
        return TABLES <= {ident["name"] for ident in registered["identifiers"]}
    except (OSError, RuntimeError):
        return False


def restore_catalog(catalog):
    if ready():
        return
    request("/namespaces", {"namespace": ["shooter"], "properties": {}}, conflict_ok=True)
    for name, metadata in catalog.items():
        request(NAMESPACE + "/register", {"name": name, "metadata-location": metadata},
                conflict_ok=True)


def maintain_catalog(catalog):
    while True:
        try:
            restore_catalog(catalog)
        except (URLError, OSError, RuntimeError) as error:
            print(f"Waiting for Iceberg catalog: {error}", file=sys.stderr, flush=True)
        time.sleep(3)


if __name__ == "__main__":
    if sys.argv[1:] == ["health"]:
        sys.exit(0 if ready() else 1)
    catalog = json.loads(Path("/bundle/catalog.json").read_text(encoding="utf-8"))
    if set(catalog) != TABLES:
        raise ValueError("The snapshot must contain exactly eight tables")
    Thread(target=maintain_catalog, args=(catalog,), daemon=True).start()
    handler = partial(SimpleHTTPRequestHandler, directory="/reports")
    ThreadingHTTPServer(("0.0.0.0", 8000), handler).serve_forever()
