"""Command line entry points: encode / decode / eval.

    python -m codeaudio encode in.wav out.svg --topk 22
    python -m codeaudio decode out.svg back.wav
    python -m codeaudio eval ref.wav back.wav

Stereo input is encoded as two independent payloads (left, right); there is no
joint-stereo transform anywhere in this format.
"""
from __future__ import annotations

import argparse
import sys

import numpy as np

from .core import make_payload, decode, Q_LEVELS, HOPS
from .io import read_wav, write_wav, resample
from .svgio import parse_svg, write_svg, to_json, from_json
from .metrics import align


def _cmd_encode(a) -> int:
    x, sr = read_wav(a.input, mono=False)
    x = resample(x, sr, a.rate)
    if x.ndim == 2 and x.shape[1] not in (1, 2):
        raise SystemExit(f"{x.shape[1]} channels: only mono or stereo input is supported")
    tracks = [x] if x.ndim == 1 else [x[:, c] for c in range(x.shape[1])]
    payloads = [make_payload(t, hop=a.hop, rate=a.rate, topk=a.topk,
                             noise_gain=a.noise_gain, with_bands=not a.no_bands)
                for t in tracks]
    p = payloads[0] if len(payloads) == 1 else payloads
    write_svg(p, a.output, player=a.player)
    if a.json:
        open(a.json, "w", encoding="utf-8").write(to_json(p))
    nz = sum(int(np.count_nonzero(c["Q"])) for c in (p if isinstance(p, list) else [p]))
    n = len(tracks[0])
    layout = "mono" if len(tracks) == 1 else "stereo (two independent payloads)"
    print(f"encoded {len(tracks)}x{n} samples @ {a.rate} Hz -> {a.output}   [{layout}]")
    print(f"  hop={a.hop}  bins/frame={a.hop}  topk={a.topk}  "
          f"non-zero coefficients={nz}  ({nz / (n / a.rate):.0f}/s"
          f"{' total' if len(tracks) > 1 else ''})")
    return 0


def _cmd_decode(a) -> int:
    if a.input.endswith(".json"):
        p = from_json(open(a.input, encoding="utf-8").read())
    else:
        p = parse_svg(a.input)
    head = p[0] if isinstance(p, list) else p
    y = decode(p)
    write_wav(a.output, y, head["rate"])
    layout = ("mono" if y.ndim == 1
              else f"{y.shape[1]} channels (independent payloads, no joint stereo)")
    print(f"decoded {len(y)} samples @ {head['rate']} Hz -> {a.output}   [{layout}]")
    return 0


def _cmd_eval(a) -> int:
    ref, sr_ref = read_wav(a.reference, mono=False)
    est, sr_est = read_wav(a.estimate, mono=False)
    if sr_ref != sr_est:
        est = resample(est, sr_est, sr_ref)
    r = ref if ref.ndim == 2 else ref[:, None]
    e = est if est.ndim == 2 else est[:, None]
    note = ""
    if r.shape[1] != e.shape[1]:
        note = (f"note: channel counts differ ({r.shape[1]} vs {e.shape[1]}); "
                f"compared after mono downmix")
        r, e = r.mean(axis=1, keepdims=True), e.mean(axis=1, keepdims=True)
    names = {1: [""], 2: ["L  ", "R  "]}.get(
        r.shape[1], [f"ch{c} " for c in range(r.shape[1])])
    for c in range(r.shape[1]):
        lag, corr, gain, snr = align(r[:, c], e[:, c])
        print(f"{names[c]}lag={lag} samples   corr={corr:.4f}   "
              f"gain={gain:.4f}   snr={snr:.2f} dB")
    if note:
        print(note)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="codeaudio", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    e = sub.add_parser("encode", help="wav -> SVG payload (mono or stereo)")
    e.add_argument("input"); e.add_argument("output")
    e.add_argument("--hop", type=int, default=1024, choices=HOPS)
    e.add_argument("--rate", type=int, default=16000, choices=(16000, 24000))
    e.add_argument("--topk", type=int, default=22,
                   help="non-zero coefficients kept per frame, per channel "
                        "(encoder-side)")
    e.add_argument("--noise-gain", type=float, default=0.5,
                   help="gain of the band-noise layer (official: 0.5)")
    e.add_argument("--no-bands", action="store_true", help="disable the noise layer")
    e.add_argument("--json", default=None, help="also write the payload as JSON")
    e.add_argument("--player", action="store_true",
                   help="embed the self-contained browser player into the SVG")
    e.set_defaults(func=_cmd_encode)

    d = sub.add_parser("decode", help="SVG or JSON payload -> wav")
    d.add_argument("input"); d.add_argument("output")
    d.set_defaults(func=_cmd_decode)

    v = sub.add_parser("eval", help="two wavs -> correlation and SNR, per channel")
    v.add_argument("reference"); v.add_argument("estimate")
    v.set_defaults(func=_cmd_eval)

    a = ap.parse_args(argv)
    return a.func(a)


if __name__ == "__main__":
    sys.exit(main())
