"""Serialise a CodeAudio payload to / from the official SVG form (and JSON).

The SVG layout mirrors the official samples byte-for-byte in structure:
    <audio xmlns="urn:audio-mdct" profile="mdct-r<rate>-h<hop>-q9-legacybg" ...>
      <g id="mdct-main">            <g at=".." gainDb="..">
        <cosine at=".." gainOffsetDb=".." bins="5:-6,-8 24:-4"/> </g> ... </g>
      <g id="stochastic-background"> <band lo=".." hi=".." knots="0s:-100 .."/></g>
    </audio>

The official format has one mono track per file.  A stereo file here is simply
two independent tracks, each one an ordinary official-shaped payload, tagged
``channel="L"`` / ``channel="R"``.  That is our own container convention, not
something the official player defines.
"""
from __future__ import annotations

import json
import math
import os
import re
import xml.etree.ElementTree as ET

import numpy as np

from .core import Q_LEVELS, band_edges_bins, GAIN_SPAN, N_KNOTS

NS = "urn:audio-mdct"
PROFILE_RE = re.compile(r"^mdct-r(?:16000|24000)-h(\d+)-q9-legacybg$")
CHANNELS = {1: (None,), 2: ("L", "R")}
PLAYER_JS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "player.js")
FONT = "ui-sans-serif, system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif"


# ---------------------------------------------------------------- parse
def _track_elements(svg_text: str) -> list[ET.Element]:
    """Every `<audio>` track in the file.

    Accepts both a plain SVG and one where the track lives in a CDATA block
    (`<metadata id="av-export-audio">`), which some official samples use.
    """
    m = re.search(r'<metadata[^>]*id="av-export-audio"[^>]*>\s*<!\[CDATA\[(.*?)\]\]>',
                  svg_text, re.S)
    inner = m.group(1) if m else svg_text
    inner = re.sub(r"<script.*?</script>", "", inner, flags=re.S)
    return list(ET.fromstring(inner).iter(f"{{{NS}}}audio"))


def _parse_track(track: ET.Element) -> dict:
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

    p = dict(rate=rate, hop=hop, length=length, Q=Q, gain_db=gain_db,
             q_max=Q_LEVELS, noise_gain=float(track.get("noiseGain")),
             bands=bands)
    if track.get("channel"):
        p["channel"] = track.get("channel")
    return p


def parse_svg(path: str):
    """Mono file -> one payload dict.  Multichannel file -> list of payloads
    (left, right), matching what :func:`write_svg` accepts."""
    tracks = _track_elements(open(path, encoding="utf-8", errors="replace").read())
    if not tracks:
        raise ValueError("no <audio> track in " + path)
    out = [_parse_track(t) for t in tracks]
    return out[0] if len(out) == 1 else out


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


def _track_markup(p: dict, channel: str | None) -> str:
    hop, rate = p["hop"], p["rate"]
    Q = np.asarray(p["Q"])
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
            off = int(round(float(gains[t]))) - base      # official files vary per row
            rows.append(f'<cosine at="{_sec(t, hop, rate)}s" gainOffsetDb="{off}" bins="{bins}"/>')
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
    chan = f' channel="{channel}"' if channel else ""
    return (f'<audio xmlns="{NS}" profile="mdct-r{rate}-h{hop}-q9-legacybg"{chan} '
            f'rate="{rate}" samples="{p["length"]}" duration="{dur:.9f}s" '
            f'noiseGain="{p.get("noise_gain", 0.5)}" peak="0.99">'
            f'<g id="mdct-main">{"".join(sections)}</g>'
            f'<g id="stochastic-background">{"".join(bl)}</g>'
            f"</audio>")


def _mmss(sec: float) -> str:
    s = int(math.floor(max(0.0, sec)))
    return f"{s // 60}:{s % 60:02d}"


def _player_markup(tracks: list) -> str:
    """Static chrome of the player: a card, a play button, a progress bar.

    Only SVG primitives, no external fonts or assets.  player.js wires it up.
    """
    head = tracks[0]
    dur = head["length"] / head["rate"]
    layout = "stereo" if len(tracks) == 2 else "mono"
    label = f"CodeAudio | {layout} | {dur:.3f} s | {head['rate']} Hz"
    return (
        '<rect x="0.5" y="0.5" width="419" height="95" rx="14" '
        'fill="#0b1220" stroke="#223047"/>'
        f'<text x="20" y="29" font-family="{FONT}" font-size="12" '
        f'fill="#8aa0b8">{label}</text>'
        '<g id="cc-play" style="cursor:pointer">'
        '<circle cx="40" cy="62" r="19" fill="#2dd4bf"/>'
        '<path id="cc-icon-play" d="M34 52 L34 72 L50 62 Z" fill="#0b1220"/>'
        '<g id="cc-icon-pause" style="display:none">'
        '<rect x="33" y="52" width="5" height="20" rx="1" fill="#0b1220"/>'
        '<rect x="42" y="52" width="5" height="20" rx="1" fill="#0b1220"/>'
        "</g></g>"
        '<rect x="72" y="58" width="280" height="8" rx="4" fill="#1b2637"/>'
        '<rect id="cc-progress" x="72" y="58" width="0" height="8" rx="4" fill="#2dd4bf"/>'
        f'<text id="cc-time" x="404" y="66" text-anchor="end" font-family="{FONT}" '
        f'font-size="11" fill="#8aa0b8">0:00 / {_mmss(dur)}</text>'
    )


def write_svg(p, path: str, title: str = "codeaudio", player: bool = False) -> None:
    """Write one payload (mono) or a list of two (stereo: left, right).

    With ``player=True`` the self-contained browser player (player.js) is
    embedded in the SVG, so the file plays when opened in a browser.
    """
    tracks = list(p) if isinstance(p, (list, tuple)) else [p]
    if len(tracks) not in CHANNELS:
        raise ValueError("only mono or stereo payloads are supported")
    first = tracks[0]
    for t in tracks[1:]:
        if (t["rate"], t["hop"], t["length"]) != (first["rate"], first["hop"], first["length"]):
            raise ValueError("stereo tracks must share rate, hop and length")
    body = "".join(_track_markup(t, ch) for t, ch in zip(tracks, CHANNELS[len(tracks)]))
    if player:
        js = open(PLAYER_JS, encoding="utf-8").read()
        if "]]>" in js:
            raise ValueError("player.js must not contain ']]>' (embedded in CDATA)")
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="420" height="96" '
               f'viewBox="0 0 420 96" id="{title}" data-codeaudio-player="1">'
               f"<metadata>{body}</metadata>{_player_markup(tracks)}"
               '<script type="text/javascript"><![CDATA[\n' + js + '\n]]></script>'
               f"</svg>")
    else:
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10" id="{title}">'
               f"<metadata>{body}</metadata></svg>")
    open(path, "w", encoding="utf-8").write(svg)


def _json_obj(p: dict) -> dict:
    d = dict(rate=p["rate"], hop=p["hop"], length=p["length"],
             Q=np.asarray(p["Q"]).astype(int).tolist(),
             gain_db=[round(float(g), 4) for g in np.asarray(p["gain_db"])],
             q_max=p.get("q_max", Q_LEVELS),
             noise_gain=p.get("noise_gain", 0.5),
             bands=None if p.get("bands") is None
             else np.asarray(p["bands"]).round(2).tolist())
    if p.get("channel"):
        d["channel"] = p["channel"]
    return d


def _from_obj(d: dict) -> dict:
    d["Q"] = np.array(d["Q"], dtype=np.int32)
    d["gain_db"] = np.array(d["gain_db"], dtype=float)
    d["bands"] = None if d["bands"] is None else np.array(d["bands"], dtype=float)
    return d


def to_json(p) -> str:
    if isinstance(p, (list, tuple)):
        return json.dumps([_json_obj(c) for c in p], indent=1)
    return json.dumps(_json_obj(p), indent=1)


def from_json(text: str):
    d = json.loads(text)
    if isinstance(d, list):
        return [_from_obj(o) for o in d]
    return _from_obj(d)
