"""Serialise a CodeAudio payload to / from the official SVG form (and JSON).

The SVG layout mirrors the official samples byte-for-byte in structure:
    <audio xmlns="urn:audio-mdct" profile="mdct-r<rate>-h<hop>-q9-legacybg" ...>
      <g id="mdct-main">            <g at=".." gainDb="..">
        <cosine at=".." gainOffsetDb=".." bins="5:-6,-8 24:-4"/> </g> ... </g>
      <g id="stochastic-background"> <band lo=".." hi=".." knots="0s:-100 .."/></g>
    </audio>
"""
from __future__ import annotations

import json
import math
import re
import xml.etree.ElementTree as ET

import numpy as np

from .core import Q_LEVELS, band_edges_bins, GAIN_SPAN, N_KNOTS

NS = "urn:audio-mdct"
PROFILE_RE = re.compile(r"^mdct-r(?:16000|24000)-h(\d+)-q9-legacybg$")


# ---------------------------------------------------------------- parse
def _track_element(svg_text: str) -> ET.Element:
    """Accept both a plain SVG and one where the track lives in a CDATA block
    (`<metadata id="av-export-audio">`), which some official samples use."""
    m = re.search(r'<metadata[^>]*id="av-export-audio"[^>]*>\s*<!\[CDATA\[(.*?)\]\]>',
                  svg_text, re.S)
    inner = m.group(1) if m else svg_text
    inner = re.sub(r"<script.*?</script>", "", inner, flags=re.S)
    return next(ET.fromstring(inner).iter(f"{{{NS}}}audio"))


def parse_svg(path: str) -> dict:
    track = _track_element(open(path, encoding="utf-8", errors="replace").read())
    rate = int(track.get("rate"))
    length = int(track.get("samples"))
    m = PROFILE_RE.match(track.get("profile", ""))
    if not m:
        raise ValueError("unsupported profile: " + str(track.get("profile")))
    hop = int(m.group(1))
    n_frames = math.ceil(length / hop) + 1

    def frame_of(v: str) -> int:
        num = round(float(v[:-1]) * rate)
        if num % hop:
            raise ValueError(f"timestamp {v} is off the hop grid")
        return num // hop

    main, background = list(track)
    Q = np.zeros((n_frames, hop), dtype=np.int32)
    gain_db = np.zeros(n_frames)
    for seg in main:
        start = frame_of(seg.get("at"))
        base = int(seg.get("gainDb"))
        for row in seg:
            t = frame_of(row.get("at"))
            gain_db[t] = base + int(row.get("gainOffsetDb"))
            for chunk in (row.get("bins") or "").split():
                idx, enc = chunk.split(":")
                first, vals = int(idx), [int(x) for x in enc.split(",")]
                Q[t, first:first + len(vals)] = vals

    edges = band_edges_bins(hop, rate)
    bands = np.zeros((len(edges) - 1, n_frames))
    for bi, band in enumerate(background):
        knots = np.array([[frame_of(a), int(g)] for a, g in
                          (pair.split(":") for pair in band.get("knots").split())], dtype=float)
        bands[bi] = np.interp(np.arange(n_frames), knots[:, 0], knots[:, 1])

    return dict(rate=rate, hop=hop, length=length, Q=Q, gain_db=gain_db,
                q_max=Q_LEVELS, noise_gain=float(track.get("noiseGain")),
                bands=bands)


# ---------------------------------------------------------------- write
def _runs(Q_row: np.ndarray) -> str:
    nz = np.nonzero(Q_row)[0]
    if len(nz) == 0:
        return ""
    out, first, vals = [], int(nz[0]), [int(Q_row[nz[0]])]
    for i in range(1, len(nz)):
        if nz[i] == nz[i - 1] + 1 and len(vals) < 16:
            vals.append(int(Q_row[nz[i]]))
        else:
            out.append(f"{first}:" + ",".join(map(str, vals)))
            first, vals = int(nz[i]), [int(Q_row[nz[i]])]
    out.append(f"{first}:" + ",".join(map(str, vals)))
    return " ".join(out)


def _sec(i: int, hop: int, rate: int) -> str:
    return f"{i * hop / rate:.8f}".rstrip("0").rstrip(".")


def write_svg(p: dict, path: str, title: str = "codeaudio") -> None:
    hop, rate = p["hop"], p["rate"]
    Q, gain_db = np.asarray(p["Q"]), np.asarray(p["gain_db"])
    T = Q.shape[0]
    sections = []
    gains = np.asarray(p["gain_db"], dtype=float)
    for s in range(0, T, GAIN_SPAN):
        base = int(round(float(gains[s])))          # the payload's dB scale, not the code max
        rows = [f'<g at="{_sec(s, hop, rate)}s" gainDb="{base}">']
        for t in range(s, min(s + GAIN_SPAN, T)):
            bins = _runs(Q[t])
            if not bins:
                continue
            rows.append(f'<cosine at="{_sec(t, hop, rate)}s" gainOffsetDb="0" bins="{bins}"/>')
        rows.append("</g>")
        sections.append("".join(rows))

    edges = band_edges_bins(hop, rate)
    bands = p.get("bands")
    bl = []
    for bi in range(len(edges) - 1):
        if bands is None:
            knots = f"0s:-120 {_sec(T - 1, hop, rate)}s:-120"
        else:
            idx = np.unique(np.linspace(0, T - 1, N_KNOTS).round().astype(int))
            if idx[0] != 0:
                idx = np.r_[0, idx]
            if idx[-1] != T - 1:
                idx = np.r_[idx, T - 1]
            knots = " ".join(f"{_sec(i, hop, rate)}s:{int(round(bands[bi, i]))}" for i in idx)
        bl.append(f'<band lo="{edges[bi]}" hi="{edges[bi + 1]}" knots="{knots}"/>')

    dur = p["length"] / rate
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10" id="{title}">'
           f'<metadata><audio xmlns="{NS}" profile="mdct-r{rate}-h{hop}-q9-legacybg" '
           f'rate="{rate}" samples="{p["length"]}" duration="{dur:.9f}s" '
           f'noiseGain="{p.get("noise_gain", 0.5)}" peak="0.99">'
           f'<g id="mdct-main">{"".join(sections)}</g>'
           f'<g id="stochastic-background">{"".join(bl)}</g>'
           f"</audio></metadata></svg>")
    open(path, "w", encoding="utf-8").write(svg)


def to_json(p: dict) -> str:
    return json.dumps(dict(rate=p["rate"], hop=p["hop"], length=p["length"],
                           Q=np.asarray(p["Q"]).astype(int).tolist(),
                           gain_db=[round(float(g), 4) for g in np.asarray(p["gain_db"])],
                           q_max=p.get("q_max", Q_LEVELS),
                           noise_gain=p.get("noise_gain", 0.5),
                           bands=None if p.get("bands") is None
                           else np.asarray(p["bands"]).round(2).tolist()), indent=1)


def from_json(text: str) -> dict:
    d = json.loads(text)
    d["Q"] = np.array(d["Q"], dtype=np.int32)
    d["gain_db"] = np.array(d["gain_db"], dtype=float)
    d["bands"] = None if d["bands"] is None else np.array(d["bands"], dtype=float)
    return d
