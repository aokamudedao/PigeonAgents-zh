# -*- coding: utf-8 -*-
import glob, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
bad = 0; tot = 0; chars = 0
for fn in sorted(glob.glob(os.path.join(HERE, "tr", "*.tsv"))):
    for ln, line in enumerate(open(fn, encoding="utf-8-sig"), 1):
        line = line.rstrip("\r\n")
        if not line or line.startswith("#"): continue
        en, zh = line.split("\t")[:2]
        if en.startswith("!"): en = en[1:]
        tot += 1
        a, b = len(en.encode()), len(zh.encode())
        if b > a:
            bad += 1
            print(f"OVER {os.path.basename(fn)}:{ln}  {b}>{a} (+{b-a})  {en!r} -> {zh!r}")
print(f"total entries {tot}, over-capacity {bad}")
