"""Container entry point: persistent full-size database, then metrics and HTTP."""
import os
import json
import sqlite3
import subprocess
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from functools import partial
from pipeline import ROOT
from generate_large import generate


if __name__ == '__main__':
    subprocess.run([sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-v'], check=True)
    if os.environ.get('DEMO_MODE', '0') == '1':
        subprocess.run([sys.executable, 'src/pipeline.py'], check=True)
    elif os.environ.get('REUSE_VERIFIED_DATA', '0') == '1':
        path = ROOT / 'data' / 'shooter_8gb.sqlite'
        report = json.loads((ROOT / 'results' / 'large_database.json').read_text())
        snapshot = json.loads((ROOT / 'results' / 'snapshot.json').read_text())
        if (path.stat().st_size != report['file_bytes']
                or report['used_bytes'] < int(float(os.environ.get('TARGET_GIB', '8')) * 1024**3)
                or report['quick_check'] != [['ok']] or report['foreign_key_errors']
                or snapshot['meta']['database_bytes'] != report['file_bytes']
                or snapshot['meta']['counts'] != report['rows']
                or snapshot['meta']['cutoff'] != report['cutoff']
                or not all(snapshot['checks'].values())):
            raise RuntimeError('Database and verified snapshot do not match; use normal startup')
        with sqlite3.connect(f'file:{path.as_posix()}?mode=ro', uri=True) as db:
            for table in ('dim_users', 'fact_sessions', 'agg_user_daily'):
                if db.execute(f'SELECT count(*) FROM {table}').fetchone()[0] != report['rows'][table]:
                    raise RuntimeError(f'Row count mismatch: {table}')
        print('Reusing the previously verified 8 GiB database and calculated metrics.', flush=True)
    else:
        target = float(os.environ.get('TARGET_GIB', '8'))
        path = ROOT / 'data' / 'shooter_8gb.sqlite'
        # Resume also verifies size/structure and rebuilds the daily mart.
        generate(path, target_gib=target, resume=path.exists())
        subprocess.run([sys.executable, 'src/pipeline.py', '--database', str(path), '--reuse-mart'], check=True)
    print('Dashboard ready: http://localhost:8000', flush=True)
    ThreadingHTTPServer(('0.0.0.0', 8000), partial(SimpleHTTPRequestHandler,
                        directory=str(ROOT / 'results'))).serve_forever()
