import contextlib
import io
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import generate_large


class LargeGenerationTest(unittest.TestCase):
    def test_real_rows_resume_and_team_consistency(self):
        scratch = generate_large.ROOT / 'data'
        scratch.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=scratch) as folder:
            root = Path(folder)
            (root / 'results').mkdir()
            database = root / 'sample.sqlite'
            with patch.object(generate_large, 'ROOT', root), contextlib.redirect_stdout(io.StringIO()):
                generate_large.generate(database, .01, 1000)
                first_size = database.stat().st_size
                generate_large.generate(database, .02, 1000, resume=True)
            self.assertGreater(database.stat().st_size, first_size)
            report = json.loads((root / 'results' / 'large_database.json').read_text())
            self.assertGreaterEqual(report['used_bytes'], .02 * 1024**3)
            self.assertEqual(report['foreign_key_errors'], [])
            db = sqlite3.connect(database)
            try:
                self.assertEqual(db.execute('SELECT count(*) FROM fact_events').fetchone()[0],
                                 36 * db.execute('SELECT count(*) FROM fact_sessions').fetchone()[0])
                bad = db.execute('''SELECT count(*) FROM (
                    SELECT match_id FROM fact_match_players GROUP BY match_id
                    HAVING count(*)<>10 OR sum(kills)<>sum(deaths) OR sum(is_win)<>5)''').fetchone()[0]
                self.assertEqual(bad, 0)
                self.assertEqual(db.execute('''SELECT count(*) FROM fact_events e
                    JOIN fact_sessions s USING(session_id)
                    WHERE e.user_id<>s.user_id OR e.event_ts<s.started_at OR e.event_ts>s.ended_at''').fetchone()[0], 0)
            finally:
                db.close()
