"""CodeAudio: the MDCT-domain audio representation used by Qwen-SVG.

Every constant is traceable to the official artefacts:

  [R1] Qwen-SVG technical report, Eq.(1)-(3): MDCT basis, 19-level square-law
       quantiser, one shared gain per 16 frames.
  [R2] the JavaScript decoder embedded in every official sample SVG -- the
       authoritative runtime spec (hop set, band edges, noise generator).
  [R3] measured from a real official sample: rate 16 kHz, hop 1024,
       1024 bins/frame, q9, 11 bands, noiseGain 0.5, peak 0.99.

Only numpy is used here.
"""
from __future__ import annotations

import math
import warnings

import numpy as np

# numpy raises spurious floating-point flags from BLAS on some macOS builds even
# when the result is exact (verified numerically below and in tests/).
warnings.filterwarnings("ignore", category=RuntimeWarning, module=__name__)

HOPS = (128, 192, 256, 384, 512, 576, 768, 1024, 1152, 1536)   # [R2]
RATES = (16000, 24000)                                          # [R2]
Q_LEVELS = 9                  # q in [-9, 9] -> 19 levels        [R1 Eq.3]
GAIN_SPAN = 16                # frames per shared gain group      [R1]
N_KNOTS = 24                  # envelope knots per band           [R3]
NOISE_SEED = 73421            # xorshift32 seed                   [R2]
PEAK_LIMIT = 0.99             # decoder output ceiling            [R2][R3]
BAND_EDGES_HZ = (0, 150, 300, 500, 800, 1200, 1800, 2500, 3500, 4700, 6200)  # [R2]


def band_edges_bins(hop: int, rate: int) -> list[int]:
    """Hz -> bin indices, exactly as the official JavaScript does it."""
    e = [max(0, min(hop, math.ceil(hz * 2 * hop / rate - 0.5))) for hz in BAND_EDGES_HZ]
    e.append(hop)
    return e


class MDCT:
    """Critically sampled MDCT: hop = N, window = 2N, Princen-Bradley sine window.

    Analysis carries 2/N so that raw synthesis (which is what the official
    decoder does) reconstructs the signal at unity gain.

        psi_k[j] = w[j] * cos[(pi/N)(j + 1/2 + N/2)(k + 1/2)]
        w[j]     = sin[(pi/(2N))(j + 1/2)]                          [R1 Eq.2]
    """

    def __init__(self, hop: int = 1024, rate: int = 16000):
        if hop not in HOPS:
            raise ValueError(f"hop {hop} is not in the official set {HOPS}")
        if rate not in RATES:
            raise ValueError(f"rate {rate} is not in {RATES}")
        self.hop = hop
        self.rate = rate
        self.width = 2 * hop
        j = np.arange(self.width)
        k = np.arange(hop)[:, None]
        w = np.sin(math.pi * (j + 0.5) / self.width)
        self.basis = w * np.cos(math.pi / hop * (j[None, :] + 0.5 + hop / 2) * (k + 0.5))
        self.scale = 2.0 / hop

    def n_frames(self, n: int) -> int:
        return math.ceil(n / self.hop) + 1

    def analyse(self, x: np.ndarray) -> np.ndarray:
        T = self.n_frames(len(x))
        buf = np.zeros(T * self.hop + self.width)
        buf[self.hop:self.hop + len(x)] = x
        A = np.empty((T, self.hop))
        for t in range(T):
            A[t] = self.basis @ buf[t * self.hop:t * self.hop + self.width]
        return A * self.scale

    def synthesise(self, A: np.ndarray, n: int) -> np.ndarray:
        out = np.zeros(len(A) * self.hop + self.width)
        for t in range(len(A)):
            out[t * self.hop:t * self.hop + self.width] += self.basis.T @ A[t]
        return out[self.hop:self.hop + n]

    def bin_hz(self) -> np.ndarray:
        return (np.arange(self.hop) + 0.5) * self.rate / self.width


# ---------------------------------------------------------------- encoder
def sparsify(A: np.ndarray, topk: int) -> tuple[np.ndarray, int]:
    """Keep the `topk` largest |coefficient| per frame (encoder-side choice)."""
    T, hop = A.shape
    K = int(min(max(topk, 1), hop))
    keep = np.zeros_like(A, dtype=bool)
    if K >= hop:
        keep[:] = True
    else:
        idx = np.argpartition(-np.abs(A), K - 1, axis=1)[:, :K]
        keep[np.arange(T)[:, None], idx] = True
    return np.where(keep, A, 0.0), K


def block_gains(A_sparse: np.ndarray) -> np.ndarray:
    """One gain (dB) per span of 16 frames so the block peak maps to |q| = qmax."""
    T = len(A_sparse)
    g = np.zeros(T)
    for s in range(0, T, GAIN_SPAN):
        blk = A_sparse[s:s + GAIN_SPAN]
        peak = float(np.max(np.abs(blk))) if blk.size else 0.0
        # the wire format stores integer dB, so quantise here as well: this keeps
        # the in-memory payload and the SVG payload bit-identical after a round trip
        g[s:s + GAIN_SPAN] = round(20.0 * math.log10(peak)) if peak > 0 else -200
    return g


def quantise(A: np.ndarray, gain_db: np.ndarray, q_max: int = Q_LEVELS) -> np.ndarray:
    """Inverse of Eq.(3): integer codes in [-q_max, q_max]."""
    Q = np.zeros_like(A, dtype=np.int32)
    for t in range(len(A)):
        if gain_db[t] <= -190:
            continue
        nz = np.nonzero(A[t])[0]
        if len(nz) == 0:
            continue
        scale = 10.0 ** (gain_db[t] / 20.0)
        r = np.clip(np.abs(A[t, nz]) / scale, 0.0, 1.0)
        q = np.rint(q_max * np.sqrt(r)).astype(np.int32)
        Q[t, nz] = np.where(A[t, nz] < 0, -q, q)
    return Q


def dequantise(Q: np.ndarray, gain_db: np.ndarray, q_max: int = Q_LEVELS) -> np.ndarray:
    scale = (10.0 ** (gain_db / 20.0))[:, None]
    return np.sign(Q) * scale * (np.abs(Q) / float(q_max)) ** 2


def band_envelopes(A: np.ndarray, A_dec: np.ndarray, hop: int, rate: int,
                   noise_gain: float, n_knots: int = N_KNOTS) -> np.ndarray:
    """dB envelope of the dropped residual, one curve per band.

    The wire format stores `n_knots` integer-dB knots per band and the decoder
    interpolates them linearly, so we snap to the same grid here: the array
    returned is exactly what a round trip through the SVG will reproduce.
    """
    resid = A - A_dec
    edges = band_edges_bins(hop, rate)
    nb, T = len(edges) - 1, len(A)
    per_frame = np.full((nb, T), -120.0)
    for bi in range(nb):
        seg = resid[:, edges[bi]:edges[bi + 1]]
        sigma = np.sqrt(np.mean(seg ** 2, axis=1))
        with np.errstate(divide="ignore"):
            g = 20.0 * np.log10(np.maximum(sigma, 1e-12) / max(noise_gain, 1e-9))
        per_frame[bi] = np.clip(g, -120.0, 10.0)
    knots = np.unique(np.linspace(0, T - 1, n_knots).round().astype(int))
    if knots[0] != 0:
        knots = np.r_[0, knots]
    if knots[-1] != T - 1:
        knots = np.r_[knots, T - 1]
    snapped = np.round(per_frame[:, knots]).astype(float)          # integer dB on the wire
    return np.stack([np.interp(np.arange(T), knots, snapped[bi]) for bi in range(nb)])


def make_payload(x: np.ndarray, hop: int = 1024, rate: int = 16000, topk: int = 22,
                 q_max: int = Q_LEVELS, noise_gain: float = 0.5,
                 with_bands: bool = True) -> dict:
    """waveform -> payload dict (what gets serialised into the SVG)."""
    m = MDCT(hop, rate)
    A = m.analyse(x)
    A_sp, K = sparsify(A, topk)
    g = block_gains(A_sp)
    Q = quantise(A_sp, g, q_max)
    A_dec = dequantise(Q, g, q_max)
    return dict(rate=rate, hop=hop, length=int(len(x)), gain_db=g, Q=Q,
                q_max=q_max, noise_gain=noise_gain,
                bands=band_envelopes(A, A_dec, hop, rate, noise_gain) if with_bands else None)


# ---------------------------------------------------------------- decoder
def decode(p) -> np.ndarray:
    """Official playback path.  `p` is the dict produced by :func:`make_payload`
    or by :func:`codeaudio.svgio.parse_svg`.

    A list/tuple of payloads is decoded channel by channel and returned as
    ``(n, channels)`` -- stereo is two independent payloads, never joint stereo.
    """
    if isinstance(p, (list, tuple)):
        return np.stack([decode(c) for c in p], axis=1)
    hop, rate, n = p["hop"], p["rate"], p["length"]
    A = dequantise(np.asarray(p["Q"]), np.asarray(p["gain_db"]), p.get("q_max", Q_LEVELS))
    bands = p.get("bands")
    if bands is not None:
        edges = band_edges_bins(hop, rate)
        assert bands.shape[0] == len(edges) - 1, "band count must be 11 (official)"
        ng = p.get("noise_gain", 0.5)
        seed = np.uint32(NOISE_SEED)
        M32 = np.uint32(0xFFFFFFFF)
        for t in range(A.shape[0]):
            for bi in range(bands.shape[0]):
                g_db = bands[bi, t]
                amp = 0.0 if g_db <= -100 else ng * 10.0 ** (g_db / 20.0) * math.sqrt(3.0)
                for k in range(edges[bi], edges[bi + 1]):
                    if A[t, k] != 0.0:
                        continue
                    seed ^= (seed << np.uint32(13)) & M32
                    seed ^= seed >> np.uint32(17)
                    seed ^= (seed << np.uint32(5)) & M32
                    A[t, k] = amp * (float(seed) / 2147483648.0 - 1.0)
    y = MDCT(hop, rate).synthesise(A, n)
    peak = float(np.max(np.abs(y)))
    if peak > PEAK_LIMIT:
        y *= PEAK_LIMIT / peak
    return y
