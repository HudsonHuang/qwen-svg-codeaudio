#!/usr/bin/env python3
"""Self-test: synthesise tones, encode, decode, and check the round trips.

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


def tmpdir():
    d = os.path.join(os.path.dirname(__file__), "_tmp")
    os.makedirs(d, exist_ok=True)
    return d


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


def test_svg_roundtrip():
    """encode -> SVG -> parse -> decode must be bit-identical to the in-memory path."""
    x = tone()
    p = ca.make_payload(x, hop=1024, rate=RATE, topk=64)
    d = tmpdir()
    f = os.path.join(d, "t.svg")
    ca.write_svg(p, f)
    q = ca.parse_svg(f)
    assert not isinstance(q, list), "a mono SVG must parse back to one payload"
    a, b = ca.decode(p), ca.decode(q)
    assert np.array_equal(a, b), "SVG round trip changed the decoded audio"
    os.remove(f)
    try:
        os.rmdir(d)
    except OSError:
        pass


def test_stereo_roundtrip():
    """Stereo is two independent payloads: one track per channel, never joint
    stereo, and each channel survives the SVG round trip untouched."""
    left = tone()
    right = tone(freqs=(330.0, 660.0, 990.0), seed=1)
    xs = np.stack([left, right], axis=1)
    ps = [ca.make_payload(xs[:, c], hop=1024, rate=RATE, topk=64) for c in range(2)]
    d = tmpdir()
    f = os.path.join(d, "stereo.svg")
    ca.write_svg(ps, f)
    q = ca.parse_svg(f)
    assert isinstance(q, list) and len(q) == 2, \
        "a stereo SVG must hold one payload per channel"
    assert [t.get("channel") for t in q] == ["L", "R"], \
        "tracks must be tagged L then R"
    both = ca.decode(q)
    assert both.shape == (len(left), 2), both.shape
    for c in range(2):
        assert np.array_equal(both[:, c], ca.decode(ps[c])), \
            f"SVG round trip changed channel {c}"
    assert not np.array_equal(both[:, 0], both[:, 1]), \
        "the two channels must stay different signals"
    j = ca.from_json(ca.to_json(ps))
    assert isinstance(j, list) and np.array_equal(ca.decode(j), both), \
        "stereo JSON round trip changed the decoded audio"
    os.remove(f)
    try:
        os.rmdir(d)
    except OSError:
        pass


def test_player_svg_is_still_parseable():
    """Embedding the browser player must not disturb the payload itself."""
    x = tone()
    p = ca.make_payload(x, hop=1024, rate=RATE, topk=64)
    d = tmpdir()
    f = os.path.join(d, "player.svg")
    ca.write_svg(p, f, player=True)
    text = open(f, encoding="utf-8").read()
    assert 'data-codeaudio-player="1"' in text, "player marker missing"
    assert "CDATA" in text and "<script" in text, "player script not embedded"
    q = ca.parse_svg(f)
    assert not isinstance(q, list), "a mono player SVG must still parse as one payload"
    assert np.array_equal(ca.decode(p), ca.decode(q)), \
        "the embedded player changed the decoded audio"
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
        "codeaudio/player.js",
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
               test_svg_roundtrip, test_stereo_roundtrip,
               test_player_svg_is_still_parseable,
               test_repo_has_no_scaffolding):
        fn()
        print(f"PASS {fn.__name__}")
    print("\nall self-tests passed")
