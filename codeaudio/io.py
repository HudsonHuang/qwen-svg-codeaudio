"""WAV helpers.  soundfile is preferred; scipy is a fallback."""
from __future__ import annotations

import numpy as np

try:
    import soundfile as sf
except Exception:                                   # pragma: no cover
    sf = None


def read_wav(path: str, mono: bool = True) -> tuple[np.ndarray, int]:
    """Float64 samples at the file's native rate, shape ``(n,)`` or ``(n, ch)``.

    ``mono=True`` (default) averages the channels; ``mono=False`` keeps them so
    that a stereo file can be encoded as two independent channel payloads.
    """
    if sf is not None:
        x, sr = sf.read(path, dtype="float64", always_2d=not mono)
    else:
        from scipy.io import wavfile
        sr, x = wavfile.read(path)
        x = x.astype(np.float64) / (32768.0 if x.dtype == np.int16 else 1.0)
        if mono and x.ndim > 1:
            x = x.mean(axis=1)
    x = np.asarray(x, dtype=np.float64)
    if not mono and x.ndim == 1:
        x = x[:, None]
    if mono and x.ndim > 1:
        x = x.mean(axis=1)
    return x, int(sr)


def resample(x: np.ndarray, sr_in: int, sr_out: int) -> np.ndarray:
    if sr_in == sr_out:
        return x
    from math import gcd
    from scipy.signal import resample_poly
    g = gcd(sr_in, sr_out)
    return resample_poly(x, sr_out // g, sr_in // g, axis=0)


def write_wav(path: str, x: np.ndarray, sr: int) -> None:
    """16-bit PCM.  A 2-D array is written as one interleaved multichannel file."""
    y = np.clip(np.asarray(x, dtype=np.float64), -1.0, 1.0)
    if sf is not None:
        sf.write(path, y, sr, subtype="PCM_16")
        return
    from scipy.io import wavfile
    wavfile.write(path, sr, (y * 32767.0).round().astype(np.int16))
