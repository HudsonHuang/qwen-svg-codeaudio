#!/usr/bin/env python3
"""Verify every example: the SVG must decode to non-empty audio of the expected
layout, ships a self-contained browser player, and where the source wav is
present the decoded audio must match it.

    python examples/check_examples.py
"""
from __future__ import annotations

import glob
import os
import re
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import codeaudio as ca  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
MIN_CORR = 0.90
PLAYER_RE = re.compile(r'<script type="text/javascript">\s*<!\[CDATA\[(.*?)\]\]></script>',
                       re.S)

# Every SVG in this directory must appear here, with the layout it must produce.
EXAMPLES = {
    "music": dict(svg="music.svg", wav="music_16k_stereo.wav", channels=2,
                  seconds=15.0, player=True),
    "speech": dict(svg="speech.svg", wav="speech.wav", channels=1,
                   seconds=10.0, player=True),
}


def player_problems(path: str, wanted: bool) -> list[str]:
    """The example must play from file:// with no network and no vendored deps."""
    if not wanted:
        return []
    text = open(path, encoding="utf-8").read()
    problems = []
    if 'data-codeaudio-player="1"' not in text:
        problems.append("missing data-codeaudio-player marker")
    if re.search(r"<script[^>]*\bsrc\s*=", text):
        problems.append("external script src")
    m = PLAYER_RE.search(text)
    if not m:
        return problems + ["no inline player script"]
    body = m.group(1).replace('"http://www.w3.org/2000/svg"', "")   # XML namespace
    if "http://" in body or "https://" in body:
        problems.append("player references a URL")
    for token in ("XMLHttpRequest", "fetch(", "import("):
        if token in body:
            problems.append(f"player uses {token.rstrip('(')}")
    return problems


def main() -> int:
    on_disk = {os.path.splitext(os.path.basename(p))[0]
               for p in glob.glob(os.path.join(HERE, "*.svg"))}
    if on_disk != set(EXAMPLES):
        print(f"example table {sorted(EXAMPLES)} != SVGs on disk {sorted(on_disk)}")
        return 1

    failed = 0
    for name, spec in EXAMPLES.items():
        svg_path = os.path.join(HERE, spec["svg"])
        p = ca.parse_svg(svg_path)
        tracks = p if isinstance(p, list) else [p]
        head = tracks[0]
        y = ca.decode(p)
        y2 = y if y.ndim == 2 else y[:, None]
        want_s = int(round(spec["seconds"] * head["rate"]))
        ok = (len(tracks) == spec["channels"] == y2.shape[1]
              and len(y2) == want_s
              and np.isfinite(y2).all() and float(np.max(np.abs(y2))) > 1e-4)
        print(f"{spec['svg']}  rate={head['rate']}  tracks={len(tracks)}  "
              f"decoded={len(y2)} samples / {y2.shape[1]} ch  "
              f"peak={np.max(np.abs(y2)):.3f}  "
              f"layout={'OK' if ok else 'FAIL'} "
              f"(expected {want_s} samples / {spec['channels']} ch)")
        if not ok:
            failed += 1
            continue

        problems = player_problems(svg_path, spec.get("player", False))
        if problems:
            print(f"  player: {', '.join(problems)}  -> FAIL")
            failed += 1
        else:
            print("  player: inline, self-contained  -> OK")

        wav = os.path.join(HERE, spec["wav"])
        if not os.path.exists(wav):
            print(f"  (no source wav for {name}; skipping the match check)")
            continue
        ref, sr = ca.read_wav(wav, mono=False)
        if sr != head["rate"] or ref.shape != y2.shape:
            print(f"  source {spec['wav']} is {sr} Hz {ref.shape}, "
                  f"decoded is {head['rate']} Hz {y2.shape}  -> FAIL")
            failed += 1
            continue
        for c in range(y2.shape[1]):
            lag, corr, gain, snr = ca.align(ref[:, c], y2[:, c])
            good = corr >= MIN_CORR
            label = "" if y2.shape[1] == 1 else "LR"[c] + "  "
            print(f"  {label}vs {spec['wav']}:  lag={lag}  corr={corr:.4f}  "
                  f"gain={gain:.4f}  snr={snr:.2f} dB  "
                  f"-> {'OK' if good else 'FAIL'} (threshold {MIN_CORR})")
            if not good:
                failed += 1
        print("  note: reproduction consistency versus our own encoder state, "
              "not a quality score")

    print(f"\n{'ALL EXAMPLES OK' if not failed else f'{failed} EXAMPLE CHECK(S) FAILED'}")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
