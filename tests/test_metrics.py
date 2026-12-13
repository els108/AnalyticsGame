import sqlite3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from pipeline import TABLES, load, build_mart, query, generate


class MetricsTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        rows = {t: [] for t in TABLES}
        rows['dim_users'] = [
            (1, '2026-01-01 08:00:00', 'pc', 'RU', 'organic', None, 0, 0),
            (2, '2026-01-01 08:00:00', 'pc', 'RU', 'organic', None, 0, 0),
            (3, '2026-01-01 08:00:00', 'pc', 'RU', 'organic', None, 1, 0),
            (4, '2026-01-01 08:00:00', 'pc', 'RU', 'organic', None, 0, 1),
            (5, '2026-01-03 08:00:00', 'pc', 'RU', 'organic', None, 0, 0),
            (6, '2026-01-02 08:00:00', 'pc', 'RU', 'organic', None, 0, 0)]
        rows['dim_calendar'] = [(f'2026-01-0{i}',) for i in range(1, 7)]
        rows['fact_sessions'] = [
            ('s1', 1, '2026-01-01 23:50:00', '2026-01-02 00:10:00', 'pc', '1'),
            ('s2', 2, '2026-01-01 12:00:00', '2026-01-01 12:30:00', 'pc', '1'),
            ('s3', 2, '2026-01-01 14:00:00', '2026-01-01 14:30:00', 'pc', '1'),
            ('s4', 1, '2026-01-03 23:00:00', None, 'pc', '1'),
            ('s5', 3, '2026-01-01 12:00:00', '2026-01-01 12:30:00', 'pc', '1'),
            ('s6', 4, '2026-01-01 12:00:00', '2026-01-01 12:30:00', 'pc', '1'),
            ('s7', 5, '2026-01-03 12:00:00', '2026-01-03 12:30:00', 'pc', '1'),
            ('s8', 2, '2026-01-04 00:00:00', '2026-01-04 00:30:00', 'pc', '1')]
        rows['fact_payments'] = [
            ('p1', 1, '2026-01-01 23:55:00', 10, 'skin', 1, '2026-01-05 00:00:00'),
            ('p2', 2, '2026-01-01 12:10:00', 20, 'skin', 1, '2026-01-02 00:00:00'),
            ('p3', 2, '2026-01-01 14:10:00', 5, 'skin', 0, None)]
        event = ('e1', '2026-01-01 12:00:00', 2, 's2', 'shop_open', '1', 'pc', '{}')
        rows['fact_events'] = [event, event]
        load(self.db, rows)
        self.cutoff = '2026-01-04 00:00:00'
        build_mart(self.db, self.cutoff)

    def tearDown(self):
        self.db.close()

    def daily(self):
        return query(self.db, '03_daily_metrics.sql', self.cutoff)

    def test_dedup_and_foreign_keys(self):
        self.assertEqual(self.db.execute('SELECT count(*) FROM fact_events').fetchone()[0], 1)
        self.assertEqual(self.db.execute('PRAGMA foreign_key_check').fetchall(), [])

    def test_exclusions_calendar_and_distinct_windows(self):
        rows = self.daily()
        self.assertEqual([r['dau'] for r in rows], [2, 0, 2])
        self.assertEqual([r['wau'] for r in rows], [2, 2, 3])
        self.assertEqual(rows[1]['new_users'], 1)  # Registered but never played.
        self.assertIsNone(rows[1]['arpdau'])

    def test_no_payment_fanout(self):
        r = self.daily()[0]
        self.assertEqual(r['sessions'], 3)
        self.assertEqual(r['revenue'], 15)
        self.assertEqual(r['payers'], 2)
        self.assertEqual(r['arpdau'], r['paying_share'] * r['arppu'])

    def test_classic_rolling_and_immature(self):
        rows = query(self.db, '04_retention.sql', self.cutoff)
        r = next(r for r in rows if r['cohort'] == '2026-01-01' and r['n'] == 1)
        self.assertEqual(r['cohort_size'], 2)
        self.assertEqual(r['classic_retention'], 0)
        self.assertEqual(r['rolling_retention'], .5)
        immature = next(r for r in rows if r['cohort'] == '2026-01-03' and r['n'] == 1)
        self.assertIsNone(immature['classic_retention'])

    def test_ltv_day_zero_and_maturity(self):
        rows = query(self.db, '05_cohort_monetization.sql', self.cutoff)
        r = next(r for r in rows if r['cohort'] == '2026-01-01' and r['n'] == 1)
        self.assertEqual(r['ltv'], 7.5)
        self.assertEqual(r['conversion'], 1)
        self.assertEqual(r['arppu'], 7.5)
        self.assertIsNone(next(r for r in rows if r['n'] == 30)['ltv'])

    def test_snapshot_refunds(self):
        build_mart(self.db, '2026-01-06 00:00:00')
        self.assertEqual(self.db.execute('SELECT sum(revenue_usd) FROM agg_user_daily').fetchone()[0], 5)

    def test_cohort_repeat_payer_counted_once(self):
        self.db.execute("INSERT INTO fact_payments VALUES ('repeat',1,'2026-01-03 23:10:00',7,'coins',0,NULL)")
        build_mart(self.db, self.cutoff)
        rows = query(self.db, '05_cohort_monetization.sql', self.cutoff)
        r = next(r for r in rows if r['cohort']=='2026-01-01' and r['n']==3)
        self.assertEqual(r['payers'], 2)
        self.assertEqual(r['conversion'], 1)
        self.assertEqual(r['net_revenue'], 22)
        self.assertEqual(r['ltv'], 11)

    def test_open_cross_midnight_exclusive_boundary(self):
        self.assertEqual(self.db.execute("SELECT playtime_sec FROM agg_user_daily WHERE user_id=1 AND dt='2026-01-01'").fetchone()[0], 1200)
        self.assertEqual(self.db.execute("SELECT playtime_sec FROM agg_user_daily WHERE user_id=1 AND dt='2026-01-03'").fetchone()[0], 3600)
        self.assertEqual(self.db.execute("SELECT count(*) FROM agg_user_daily WHERE dt='2026-01-04'").fetchone()[0], 0)
        build_mart(self.db, '2026-01-02 00:00:00')
        self.assertEqual(self.db.execute('SELECT playtime_sec FROM agg_user_daily WHERE user_id=1').fetchone()[0], 600)

    def test_rebuild_idempotent(self):
        before = self.db.execute('SELECT * FROM agg_user_daily ORDER BY dt,user_id').fetchall()
        build_mart(self.db, self.cutoff)
        self.assertEqual(before, self.db.execute('SELECT * FROM agg_user_daily ORDER BY dt,user_id').fetchall())

    def test_generator_deterministic(self):
        self.assertEqual(generate(days=5, users=20), generate(days=5, users=20))


if __name__ == '__main__':
    unittest.main()
