"""Generate a reproducible behavioural warehouse of at least 8 GiB."""
import argparse
from behaviour_model import generate, MODEL

if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', default='data/shooter_8gb.sqlite')
    p.add_argument('--target-gib', type=float, default=8)
    p.add_argument('--batch', type=int, default=5000)
    p.add_argument('--users', type=int, default=100000)
    p.add_argument('--days', type=int, default=120)
    p.add_argument('--seed', type=int, default=42)
    p.add_argument('--resume', action='store_true')
    a = p.parse_args()
    if a.target_gib <= 0 or not 1 <= a.batch <= 10000 or a.users < 20 or a.days < 31:
        p.error('positive target; batch 1..10000; users >=20; days >=31')
    generate(a.output, a.target_gib, a.batch, a.resume, a.users, a.days, a.seed)
