#!/usr/bin/env python3
"""Self-test: synthesise a tone, encode, decode, and check the round trip.

Run either way:
    python tests/test_roundtrip.py
    pytest -q tests/test_roundtrip.py
"""
from __future__ import annotations

import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import codeaudio as ca  # noqa: E402

RATE = 16000
DUR = 1.0


def tone(freqs=(220.0, 440.0, 880.0), rate=RATE, dur=DUR, seed=0):
    t = np.arange(int(rate * dur)) / rate
    x = sum(np.sin(2 * np.pi * f * t) for f in freqs) / len(freqs)
    x = x + 0.02 * np.random.RandomState(seed).randn(len(x))
    return 0.5 * x / np.max(np.abs(x))


def snr_db(ref, est):
    n = min(len(ref), len(est))
    e = est[:n] - ref[:n]
    return 10 * np.log10((ref[:n] ** 2).sum() / ((e ** 2).sum() + 1e-30))


def test_perfect_reconstruction():
    """All coefficients, no quantisation: only the transform is in the path."""
    m = ca.MDCT(1024, RATE)
    x = tone()
    y = m.synthesise(m.analyse(x), len(x))
    s = snr_db(x, y)
    assert s > 200, f"full-coefficient round trip only {s:.1f} dB"


def test_quantised_roundtrip():
    """The shipped path: top-K + q9 + band noise.  Threshold is measured on
    this machine and left with a wide margin."""
    x = tone()
    p = ca.make_payload(x, hop=1024, rate=RATE, topk=64, noise_gain=0.5)
    y = ca.decode(p)
    s = snr_db(x, y)
    assert s > 12.0, f"tone round trip {s:.1f} dB is below the 12 dB floor"
    print(f"  quantised tone round trip: {s:.2f} dB")


def test_svg_roundtrip(tmp_path=None):
    """encode -> SVG -> parse -> decode must be bit-identical to the in-memory path."""
    x = tone()
    p = ca.make_payload(x, hop=1024, rate=RATE, topk=64)
    d = tmp_path or os.path.join(os.path.dirname(__file__), "_tmp")
    os.makedirs(d, exist_ok=True)
    f = os.path.join(d, "t.svg")
    ca.write_svg(p, f)
    q = ca.parse_svg(f)
    a, b = ca.decode(p), ca.decode(q)
    assert np.array_equal(a, b), "SVG round trip changed the decoded audio"
    os.remove(f)
    try:
        os.rmdir(d)
    except OSError:
        pass


def test_repo_has_no_scaffolding():
    """Guard against experiment scripts or cached artefacts sneaking in."""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    allowed = {
        "codeaudio/__init__.py", "codeaudio/__main__.py", "codeaudio/core.py",
        "codeaudio/svgio.py", "codeaudio/metrics.py", "codeaudio/io.py",
        "tests/test_roundtrip.py", "README.md", "PUBLISH.md", "LICENSE",
        "requirements.txt", ".gitignore", "ATTRIBUTION.md",
    }
    allowed_prefixes = ("examples/",)
    found = set()
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in {".git", "__pycache__", ".pytest_cache"}]
        filenames[:] = [f for f in filenames if f not in {".DS_Store"}]
        for fn in filenames:
            rel = os.path.relpath(os.path.join(dirpath, fn), root)
            found.add(rel.replace(os.sep, "/"))
    extra = {f for f in found - allowed if not f.startswith(allowed_prefixes)}
    assert not extra, f"unexpected files in the repo: {sorted(extra)}"


if __name__ == "__main__":
    for fn in (test_perfect_reconstruction, test_quantised_roundtrip,
               test_svg_roundtrip, test_repo_has_no_scaffolding):
        fn()
        print(f"PASS {fn.__name__}")
    print("\nall self-tests passed")
