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
import behaviour_model as generate_large


class LargeGenerationTest(unittest.TestCase):
    def test_real_rows_resume_and_team_consistency(self):
        scratch = generate_large.ROOT / 'data'
        scratch.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=scratch) as folder:
            root = Path(folder)
            (root / 'results').mkdir()
            database = root / 'sample.sqlite'
            with patch.object(generate_large, 'ROOT', root), contextlib.redirect_stdout(io.StringIO()):
                generate_large.generate(database, .01, 1000, users=2000, days=60)
                first_size = database.stat().st_size
                before = sqlite3.connect(database)
                behaviour = before.execute('SELECT * FROM fact_sessions ORDER BY session_id').fetchall()
                before.close()
                generate_large.generate(database, first_size/1024**3+.01, 1000, resume=True, users=2000, days=60)
            self.assertGreater(database.stat().st_size, first_size)
            report = json.loads((root / 'results' / 'large_database.json').read_text())
            self.assertGreaterEqual(report['used_bytes'], .02 * 1024**3)
            self.assertEqual(report['foreign_key_errors'], [])
            db = sqlite3.connect(database)
            try:
                self.assertEqual(behaviour, db.execute('SELECT * FROM fact_sessions ORDER BY session_id').fetchall())
                self.assertGreater(db.execute('SELECT count(*) FROM fact_events').fetchone()[0], len(behaviour))
                self.assertEqual(db.execute('SELECT count(DISTINCT session_id) FROM fact_events').fetchone()[0], len(behaviour))
                self.assertGreater(db.execute('SELECT count(DISTINCT sessions_cnt) FROM agg_user_daily').fetchone()[0], 1)
                self.assertGreater(db.execute('SELECT count(DISTINCT matches_cnt) FROM agg_user_daily').fetchone()[0], 3)
                self.assertGreater(db.execute("SELECT count(*) FROM dim_users WHERE date(registered_at)>=date(?,'-5 days')", (report['cutoff'],)).fetchone()[0], 0)
                offsets = db.execute('''SELECT count(*) FROM agg_user_daily a JOIN dim_users u USING(user_id)
                  WHERE (julianday(a.dt)-julianday(date(u.registered_at))) % 7 <> 0''').fetchone()[0]
                self.assertGreater(offsets, len(behaviour)*.2)
                bad = db.execute('''SELECT count(*) FROM (
                    SELECT match_id FROM fact_match_players GROUP BY match_id
                    HAVING count(*)<>10 OR sum(kills)<>sum(deaths) OR sum(is_win)<>5)''').fetchone()[0]
                self.assertEqual(bad, 0)
                self.assertEqual(db.execute('''SELECT count(*) FROM fact_events e
                    JOIN fact_sessions s USING(session_id)
                    WHERE e.user_id<>s.user_id OR e.event_ts<s.started_at OR e.event_ts>s.ended_at''').fetchone()[0], 0)
                self.assertEqual(db.execute('''SELECT count(*) FROM fact_match_players p
                    JOIN fact_matches m USING(match_id) WHERE NOT EXISTS (
                    SELECT 1 FROM fact_sessions s WHERE s.user_id=p.user_id
                    AND s.started_at<=m.started_at AND s.ended_at>=m.ended_at)''').fetchone()[0], 0)
                self.assertEqual(db.execute('''SELECT count(*) FROM fact_payments p WHERE NOT EXISTS (
                    SELECT 1 FROM fact_sessions s WHERE s.user_id=p.user_id
                    AND s.started_at<=p.paid_at AND s.ended_at>=p.paid_at)''').fetchone()[0], 0)
                from pipeline import query
                retention = query(db, '04_retention.sql', report['cutoff'])
                def weighted(n):
                    rows = [r for r in retention if r['n']==n and r['classic_retention'] is not None]
                    return sum(r['classic_retention']*r['cohort_size'] for r in rows)/sum(r['cohort_size'] for r in rows)
                self.assertTrue(.10 < weighted(1) < .80)
                self.assertTrue(0 < weighted(30) < weighted(7) < weighted(1))
                self.assertLess(weighted(14), .50)
            finally:
                db.close()

    def test_behaviour_is_reproducible(self):
        records, people = generate_large.player_model(200,40,42)
        self.assertEqual((records,people),generate_large.player_model(200,40,42))
        self.assertEqual(generate_large.day_facts(15,people,42),generate_large.day_facts(15,people,42))
