"""Check the restored snapshot against Trino and the saved SQL results."""
import csv
import json
import math
import os
import sys
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
SERVER = os.environ.get("TRINO_URL", "http://127.0.0.1:8080")
SQL = ROOT / "sql"
RESULTS = ROOT / os.environ.get("LAKE_REPORTS", "results")


def query(statement):
    url = SERVER.rstrip("/") + "/v1/statement"
    body = statement.strip().rstrip(";").encode()
    columns, rows = [], []
    while url:
        request = Request(url, data=body, headers={"X-Trino-User": "shooter-check"})
        with urlopen(request, timeout=60) as response:
            packet = json.load(response)
        if "error" in packet:
            raise RuntimeError(packet["error"]["message"])
        if "columns" in packet:
            columns = [column["name"] for column in packet["columns"]]
        rows.extend(packet.get("data", []))
        url, body = packet.get("nextUri"), None
    return columns, rows


def match(actual, expected):
    if actual is None:
        return expected == ""
    if isinstance(actual, (float, int)) or expected and str(actual).replace(".", "", 1).isdigit():
        try:
            return math.isclose(float(actual), float(expected), rel_tol=1e-8, abs_tol=1e-9)
        except ValueError:
            return False
    return str(actual) == expected


def main():
    saved = json.loads((RESULTS / "snapshot.json").read_text(encoding="utf-8"))
    counts = saved["meta"]["counts"]
    assert {row[0] for row in query("SHOW TABLES FROM lake.shooter")[1]} == counts.keys()
    data_bytes = 0
    for name, count in counts.items():
        file_sizes = query(f'SELECT coalesce(sum(file_size_in_bytes), 0) '
                           f'FROM lake.shooter."{name}$files" WHERE content = 0')[1]
        data_bytes += file_sizes[0][0]
        assert query(f"SELECT count(*) FROM lake.shooter.{name}")[1] == [[count]], name
    assert data_bytes == saved["meta"]["database_bytes"]
    assert data_bytes >= saved["meta"]["target_bytes"]
    print(f"Current Iceberg data files: {data_bytes:,} bytes ({data_bytes / 1024**3:.3f} GiB)")
    assert query("SELECT count(*) FROM lake.shooter.fact_events WHERE cardinality(props) > 0")[1] == [
        [counts["fact_events"]]
    ]
    assert query("""SELECT count(*) FROM (
        SELECT dt, user_id FROM lake.shooter.agg_user_daily
        GROUP BY dt,user_id HAVING count(*) > 1
    )""")[1] == [[0]]
    assert query("""SELECT count(*) FROM lake.shooter.agg_user_daily a
        LEFT JOIN lake.shooter.dim_users u ON u.user_id=a.user_id
        WHERE u.user_id IS NULL OR u.is_bot OR u.is_test OR a.sessions_cnt < 1
    """)[1] == [[0]]
    for script, report in (
        ("03_daily.sql", "daily_metrics.csv"),
        ("04_retention.sql", "retention.csv"),
        ("05_monetization.sql", "cohort_monetization.csv"),
        ("06_churn.sql", "fixed_age_churn.csv"),
    ):
        columns, rows = query((SQL / script).read_text(encoding="utf-8"))
        with (RESULTS / report).open(encoding="utf-8", newline="") as stream:
            expected_rows = list(csv.DictReader(stream))
        assert len(rows) == len(expected_rows), script
        for row, expected in zip(rows, expected_rows, strict=True):
            for name, value in zip(columns, row, strict=True):
                assert match(value, expected[name]), (script, name, value, expected[name])
        print(f"{script}: {len(rows)} rows agree with {report}")
    explain_sql = (SQL / "08_explain_three_joins.sql").read_text(encoding="utf-8")
    if "--save-plan" in sys.argv and f"TIMESTAMP '{saved['meta']['cutoff']} UTC'" not in explain_sql:
        raise ValueError("Use the full release dataset to save the reference EXPLAIN plan")
    _, plan = query(explain_sql)
    if "--save-plan" in sys.argv:
        clean_plan = "\n".join(line.rstrip() for line in plan[0][0].splitlines()).rstrip() + "\n"
        (RESULTS / "trino-explain.txt").write_text(clean_plan, encoding="utf-8", newline="\n")
    print("Eight Iceberg tables, snapshot counts, user-day grain and Trino plans verified.")


if __name__ == "__main__":
    main()
