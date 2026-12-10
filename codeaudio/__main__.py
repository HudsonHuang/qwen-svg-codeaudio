"""Command line entry points: encode / decode / eval.

    python -m codeaudio encode in.wav out.svg --topk 22
    python -m codeaudio decode out.svg back.wav
    python -m codeaudio eval ref.wav back.wav
"""
from __future__ import annotations

import argparse
import sys

import numpy as np

from .core import make_payload, decode, Q_LEVELS, HOPS
from .io import read_wav, write_wav, resample
from .svgio import parse_svg, write_svg, to_json
from .metrics import align


def _cmd_encode(a) -> int:
    x, sr = read_wav(a.input)
    x = resample(x, sr, a.rate)
    p = make_payload(x, hop=a.hop, rate=a.rate, topk=a.topk,
                     noise_gain=a.noise_gain, with_bands=not a.no_bands)
    write_svg(p, a.output)
    if a.json:
        open(a.json, "w", encoding="utf-8").write(to_json(p))
    nz = int(np.count_nonzero(p["Q"]))
    print(f"encoded {len(x)} samples @ {a.rate} Hz -> {a.output}")
    print(f"  hop={a.hop}  bins/frame={a.hop}  topk={a.topk}  "
          f"non-zero coefficients={nz}  ({nz / (len(x) / a.rate):.0f}/s)")
    return 0


def _cmd_decode(a) -> int:
    if a.input.endswith(".json"):
        from .svgio import from_json
        p = from_json(open(a.input, encoding="utf-8").read())
    else:
        p = parse_svg(a.input)
    y = decode(p)
    write_wav(a.output, y, p["rate"])
    print(f"decoded {len(y)} samples @ {p['rate']} Hz -> {a.output}")
    return 0


def _cmd_eval(a) -> int:
    ref, sr_ref = read_wav(a.reference)
    est, sr_est = read_wav(a.estimate)
    if sr_ref != sr_est:
        est = resample(est, sr_est, sr_ref)
    lag, corr, gain, snr = align(ref, est)
    print(f"lag={lag} samples   corr={corr:.4f}   gain={gain:.4f}   snr={snr:.2f} dB")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="codeaudio", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    e = sub.add_parser("encode", help="wav -> SVG payload")
    e.add_argument("input"); e.add_argument("output")
    e.add_argument("--hop", type=int, default=1024, choices=HOPS)
    e.add_argument("--rate", type=int, default=16000, choices=(16000, 24000))
    e.add_argument("--topk", type=int, default=22,
                   help="non-zero coefficients kept per frame (encoder-side)")
    e.add_argument("--noise-gain", type=float, default=0.5,
                   help="gain of the band-noise layer (official: 0.5)")
    e.add_argument("--no-bands", action="store_true", help="disable the noise layer")
    e.add_argument("--json", default=None, help="also write the payload as JSON")
    e.set_defaults(func=_cmd_encode)

    d = sub.add_parser("decode", help="SVG or JSON payload -> wav")
    d.add_argument("input"); d.add_argument("output")
    d.set_defaults(func=_cmd_decode)

    v = sub.add_parser("eval", help="two wavs -> correlation and SNR")
    v.add_argument("reference"); v.add_argument("estimate")
    v.set_defaults(func=_cmd_eval)

    a = ap.parse_args(argv)
    return a.func(a)


if __name__ == "__main__":
    sys.exit(main())
