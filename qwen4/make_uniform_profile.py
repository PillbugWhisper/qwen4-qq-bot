#!/usr/bin/env python3
"""Create a uniform Strata expert profile (fallback when no calibration profile exists).

Usage:
    python make_uniform_profile.py --out C:\\Qwen4-35B-A3B\\model\\expert-profile.bin
"""
import argparse
import struct
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--layers", type=int, default=40)
    ap.add_argument("--experts", type=int, default=256)
    args = ap.parse_args()

    pairs = [(layer, e) for layer in range(args.layers) for e in range(args.experts)]
    table = [[-1] * args.experts for _ in range(args.layers)]
    for slot, (layer, e) in enumerate(pairs):
        table[layer][e] = slot

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "wb") as f:
        f.write(b"STRP" + struct.pack(
            "<5I", 1, args.layers, args.experts, len(pairs), len(pairs)
        ))
        for layer, e in pairs:
            f.write(struct.pack("<HH", layer, e))
        for layer in range(args.layers):
            f.write(struct.pack("<%di" % args.experts, *table[layer]))
    print(out, out.stat().st_size)


if __name__ == "__main__":
    main()
