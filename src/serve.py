"""Container entry point: persistent full-size database, then metrics and HTTP."""
import os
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
    else:
        target = float(os.environ.get('TARGET_GIB', '8'))
        path = ROOT / 'data' / 'shooter_8gb.sqlite'
        # Resume also verifies size/structure and rebuilds the daily mart.
        generate(path, target_gib=target, resume=path.exists())
        subprocess.run([sys.executable, 'src/pipeline.py', '--database', str(path), '--reuse-mart'], check=True)
    print('Dashboard ready: http://localhost:8000', flush=True)
    ThreadingHTTPServer(('0.0.0.0', 8000), partial(SimpleHTTPRequestHandler,
                        directory=str(ROOT / 'results'))).serve_forever()
