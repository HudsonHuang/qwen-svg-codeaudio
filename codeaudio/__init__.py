"""CodeAudio: the audio representation used by Qwen-SVG, reimplemented.

The format is MDCT coefficients, sparsified and quantised into readable code,
with a low-level noise envelope filling the bins that were dropped.

    >>> import codeaudio as ca
    >>> payload = ca.make_payload(x, topk=22)     # x: mono float waveform
    >>> y = ca.decode(payload)                    # official playback path
    >>> ca.write_svg(payload, "out.svg")          # the payload the official player reads
    >>> both = ca.decode([payload, payload])      # stereo: one payload per channel

Reference: https://github.com/QwenLM/Qwen-SVG
"""
from .core import (MDCT, Q_LEVELS, GAIN_SPAN, N_KNOTS, NOISE_SEED, PEAK_LIMIT,
                   BAND_EDGES_HZ, HOPS, RATES, band_edges_bins, sparsify,
                   block_gains, quantise, dequantise, band_envelopes,
                   make_payload, decode)
from .svgio import parse_svg, write_svg, to_json, from_json
from .metrics import align
from .io import read_wav, write_wav, resample

__version__ = "0.3.0"
__all__ = ["MDCT", "Q_LEVELS", "GAIN_SPAN", "N_KNOTS", "NOISE_SEED", "PEAK_LIMIT",
           "BAND_EDGES_HZ", "HOPS", "RATES", "band_edges_bins", "sparsify",
           "block_gains", "quantise", "dequantise", "band_envelopes",
           "make_payload", "decode", "parse_svg", "write_svg", "to_json",
           "from_json", "align", "read_wav", "write_wav", "resample"]
