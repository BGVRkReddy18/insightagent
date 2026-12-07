"""Write synthetic datasets + answer keys.

    python -m insightagent.synth --out samples --seeds 7          # demo samples (committed)
    python -m insightagent.synth --out eval/datasets --seeds 1 2 3   # evaluation sets (git-ignored)
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from insightagent.synth import shopco, subscriptions, tickets

GENERATORS = {"shopco": shopco, "subscriptions": subscriptions, "tickets": tickets}


def write(out: Path, seed: int, names: list[str], with_seed_suffix: bool) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for name in names:
        df, key = GENERATORS[name].generate(seed)
        stem = f"{name}_s{seed}" if with_seed_suffix else name
        csv = out / f"{stem}.csv"
        df.to_csv(csv, index=False)
        (out / f"{stem}.answers.json").write_text(json.dumps(key, indent=2, default=str), encoding="utf-8")
        written.append(csv)
        print(f"  {csv}  ({len(df):,} rows)")
    return written


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="samples")
    ap.add_argument("--seeds", type=int, nargs="+", default=[7])
    ap.add_argument("--only", nargs="*", choices=list(GENERATORS), default=list(GENERATORS))
    a = ap.parse_args()
    for s in a.seeds:
        write(Path(a.out), s, a.only, with_seed_suffix=len(a.seeds) > 1 or a.out != "samples")


if __name__ == "__main__":
    main()
