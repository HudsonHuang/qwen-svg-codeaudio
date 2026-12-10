#!/usr/bin/env python3
"""Verify every example: the SVG must decode to non-empty audio, and where the
source wav is present the decoded audio must match it.

    python examples/check_examples.py
"""
from __future__ import annotations

import glob
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import codeaudio as ca  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
MIN_CORR = 0.90


def main() -> int:
    svgs = sorted(glob.glob(os.path.join(HERE, "*.svg")))
    if not svgs:
        print("no examples found"); return 1
    failed = 0
    for svg in svgs:
        name = os.path.splitext(os.path.basename(svg))[0]
        p = ca.parse_svg(svg)
        y = ca.decode(p)
        ok = len(y) > 0 and np.isfinite(y).all() and np.max(np.abs(y)) > 1e-4
        print(f"{name}.svg  rate={p['rate']}  samples={p['length']}  "
              f"decoded={len(y)}  peak={np.max(np.abs(y)):.3f}  "
              f"nonempty={'OK' if ok else 'FAIL'}")
        if not ok:
            failed += 1
            continue
        wav = os.path.join(HERE, name + ".wav")
        if not os.path.exists(wav):
            print(f"  (no source wav for {name}; skipping the match check)")
            continue
        ref, sr = ca.read_wav(wav)
        assert sr == p["rate"], (sr, p["rate"])
        assert len(ref) == len(y), (len(ref), len(y))
        lag, corr, gain, snr = ca.align(ref, y)
        good = corr >= MIN_CORR
        print(f"  vs {name}.wav:  lag={lag}  corr={corr:.4f}  gain={gain:.4f}  "
              f"snr={snr:.2f} dB  -> {'OK' if good else 'FAIL'} (threshold {MIN_CORR})")
        print(f"  note: this is reproduction consistency versus our own encoder state, "
              f"not a quality score")
        if not good:
            failed += 1
    print(f"\n{'ALL EXAMPLES OK' if not failed else f'{failed} EXAMPLE(S) FAILED'}")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
