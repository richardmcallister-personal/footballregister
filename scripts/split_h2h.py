#!/usr/bin/env python3
"""Split a rebuilt all-nations head-to-head file into public/data/h2h/<nation id>.json, one per nation,
so a nation page fetches only its own record. Usage: python3 scripts/split_h2h.py h2h_all.json"""
import json, pathlib, sys
OUT = pathlib.Path(__file__).resolve().parents[1] / "public" / "data" / "h2h"
OUT.mkdir(exist_ok=True)
h = json.load(open(sys.argv[1], encoding="utf-8"))
for nid, rec in h.items():
    json.dump(rec, open(OUT / f"{nid}.json", "w", encoding="utf-8"), ensure_ascii=False)
print("written:", len(h))
