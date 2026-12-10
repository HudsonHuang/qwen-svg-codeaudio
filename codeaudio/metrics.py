"""Alignment + two numbers.  This is *reproduction evidence*, not quality eval.

    corr  sample-wise Pearson r between the reference and the estimate after
          removing the best integer lag
    snr   10*log10( sum ref^2 / sum (ref - gain*est)^2 ) at that lag
    gain  the least-squares gain that best matches the two levels

The pair (corr, snr) is exactly how we check that our decoder matches the
official demo (0.9986 / 25.6 dB); nothing else lives in this module.

The lag search is an FFT cross-correlation: on 15 s stereo it is ~0.05 s
instead of ~10 s for a direct sum, with identical results.
"""
from __future__ import annotations

import numpy as np


def align(ref: np.ndarray, est: np.ndarray) -> tuple[int, float, float, float]:
    """Return ``(lag, corr, gain, snr_db)`` for the best integer alignment.

    ``lag > 0`` means the estimate is *earlier* than the reference.
    """
    n = min(len(ref), len(est))
    a, b = est[:n], ref[:n]
    nfft = 1 << int(np.ceil(np.log2(max(2 * n - 1, 2))))
    c = np.fft.irfft(np.fft.rfft(b, nfft) * np.conj(np.fft.rfft(a, nfft)), nfft)
    # same layout as np.correlate(b, a, "full"): index i <-> lag i - (n - 1)
    full = np.concatenate([c[nfft - (n - 1):], c[:n]]) if n > 1 else c[:1]
    lag = int(full.argmax() - (n - 1))
    if lag >= 0:
        a2, b2 = a[:n - lag], b[lag:n]
    else:
        a2, b2 = a[-lag:n], b[:n + lag]
    if len(a2) < 16:
        raise ValueError("signals are too different in length to align")
    gain = float((a2 * b2).sum() / ((a2 * a2).sum() + 1e-30))
    err = b2 - gain * a2
    snr = float(10 * np.log10((b2 ** 2).sum() / ((err ** 2).sum() + 1e-30)))
    return lag, float(np.corrcoef(a2, b2)[0, 1]), gain, snr
