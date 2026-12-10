# codeaudio

A compact, dependency-light reimplementation of **CodeAudio**, the audio
representation introduced in **Qwen-SVG**.

> Official project: <https://github.com/QwenLM/Qwen-SVG>
> Official assets (demo SVG / MP3, technical report) are **not** redistributed
> here. Get them from the link above. All rights to those assets belong to the
> Qwen team.

CodeAudio stores audio as **MDCT coefficients written as readable code**:
per frame, a few frequency bins with small signed integer weights, plus a coarse
band-noise envelope that fills the bins that were dropped. A ~130-line decoder
turns that back into a waveform with no neural network anywhere.

This repository contains only what is needed to round-trip that format:
an encoder, the official playback path, and the two-file comparison used to
prove the decoder is faithful.

```bash
pip install -r requirements.txt
python tests/test_roundtrip.py        # ~2 s, no downloads needed
```

---

## How accurate is this reimplementation?

One number, one method.

**Our decoder, fed the official demo SVG, reproduces the official demo MP3 with
sample-wise correlation 0.9986 and SNR 25.6 dB.**

How it was measured:

1. Take an official sample SVG (the `<audio>` track is either native markup or a
   CDATA payload inside `<metadata id="av-export-audio">`).
2. Decode it with `codeaudio.parse_svg` + `codeaudio.decode` → waveform *y*.
3. Decode the official MP3 that ships next to it → waveform *ref*.
4. Find the integer lag that maximises cross-correlation, apply the
   least-squares gain, then compute Pearson *r* and
   `10·log10(Σref² / Σ(ref − gain·y)²)` on the aligned overlap.

The residual is exactly MP3 encoding loss plus the 576-sample MP3 encoder delay
we align away — i.e. the two waveforms are the same signal. There is **no neural
post-processing** in this path, by design.

Reproduce it with the same two files:

```bash
python -m codeaudio decode official-demo.svg ours.wav
python -m codeaudio eval  official-demo.mp3.wav ours.wav
# -> lag=576 samples   corr=0.9986   gain=0.9985   snr=25.6 dB
```

---

## Examples

Two examples ship with the repo, each a real `encode` output (not a
placeholder). Licences and required attribution are in [`ATTRIBUTION.md`](ATTRIBUTION.md).

| example | audio | encoder setting | files |
|---|---|---|---|
| music | **15.00 s stereo** @ 16 kHz — “24 Ton Elephant (ft The.Spirit.Of.Light)” by **Kaer_Trouz** (ccMixter) — **CC BY 3.0** | `--topk 96` per channel | `examples/music_16k_stereo.wav`, `examples/music.svg` |
| speech | 10.00 s mono @ 16 kHz — LibriTTS dev-clean `2803_154320_000001_000000`, speaker 2803 — **CC BY 4.0** | `--topk 48` | `examples/speech.wav`, `examples/speech.svg` |

```bash
# every example decodes to audio; the music one comes back 15 s, 2 channels
python -m codeaudio decode examples/music.svg  /tmp/music_out.wav
python -m codeaudio decode examples/speech.svg /tmp/speech_out.wav

# where the source wav ships too, check that our decode matches it.
# eval prints one line per channel: L and R for the music example.
python -m codeaudio eval examples/music_16k_stereo.wav /tmp/music_out.wav
python -m codeaudio eval examples/speech.wav          /tmp/speech_out.wav

# or check all examples at once (layout + correlation)
python examples/check_examples.py
```

The `eval` numbers above are **reproduction consistency** — decode(encode(x))
versus x for our own encoder — **not a quality score**. See the WIP note below.

---

## Stereo

The official format stores **one sample stream per file** — the `<audio>`
element carries `rate` and `samples` and has no channel field, and every
official sample we have is mono — so it defines no stereo or joint-stereo
representation. This repo handles stereo by encoding **left and right as two
fully independent payloads** and
writing them as two `<audio>` tracks inside the same SVG, tagged
`channel="L"` / `channel="R"`. `decode` decodes each track separately and
interleaves the two waveforms into a two-channel wav.

What that means, stated plainly:

* **The bitrate doubles, exactly.** Each channel is a complete standalone
  CodeAudio stream (the music example keeps 96 coefficients per frame *per
  channel*, ≈3.0 k coefficients/s in total).
* **No mid/side, no joint coding.** The channels never share information, so a
  stereo file costs 2× the tokens of the same content in mono.
* The two-track container is **our** convention, not something the official
  runtime defines. We have not verified that the official player accepts a
  two-track file; our parser and decoder do.
* Mono files are unchanged: one track, no `channel` attribute.

---

## Parameters

Everything the format fixes, and where each value comes from.

| Parameter | Value | Notes |
|---|---|---|
| sample rate | `16000` Hz (also `24000`) | only these two in the format |
| hop | `1024` samples = 64 ms (also `512`) | encoded in the profile string |
| window | `2 × hop` = 2048 samples | Princen-Bradley sine window, 50 % overlap |
| bins per frame | `= hop` = 1024 | critically sampled |
| basis | `ψ_k[j] = w[j]·cos[(π/N)(j+½+N/2)(k+½)]` | report Eq. (2) |
| quantiser | `q9`: integers −9…9, 19 levels, **square law** | `≈4.3 bit` per kept coefficient |
| dequantiser | `a = sign(q)·10^(g/20)·(|q|/9)²` | report Eq. (3) |
| gain | one integer dB per **16 frames** | the block peak maps to `|q| = 9` |
| noise layer | **11 bands**, `noiseGain = 0.5` | fills bins whose coefficient is 0 |
| band edges (h1024, bins) | 0, 19, 38, 64, 102, 154, 230, 320, 448, 602, 794, 1024 | ↔ 0, 148, 297, 500, 797, 1203, 1797, 2500, 3500, 4703, 6203, 8000 Hz |
| band edges (h512, bins) | 0, 10, 19, 32, 51, 77, 115, 160, 224, 301, 397, 512 | same Hz edges |
| noise envelope | 24 integer-dB knots per band | interpolated linearly |
| noise generator | xorshift32, seed `73421`, uniform in [−1,1) | deterministic |
| output ceiling | peak-limited to `0.99` | applied only if exceeded |

### How many precision knobs are there? One, and it is not exposed.

We checked this against a real official sample rather than assuming:

* **Coefficient precision is not adjustable.** The official runtime validates the
  profile with `^mdct-r(16000|24000)-h(\d+)-q9-legacybg$` — `q9` is a **literal**.
  A file with any other quantiser is rejected by the official player. So there is
  exactly one official precision, and this repo hardcodes it (`Q_LEVELS = 9`).
* **`noiseGain` is a free attribute** (the runtime accepts `0 … 2`), and it is the
  only scalar in the format that trades injected noise against fidelity.
  It is exposed as `--noise-gain`, default `0.5`.
* `--hop` (512 / 1024) is a structural profile parameter, not a precision knob —
  both variants exist in the wild. `--topk` is an encoder-side choice (how many
  coefficients to keep); the official encoder is unpublished, so there is no
  "official" value to match.
* The **band count is fixed at 11** by the official decoder and is deliberately
  *not* a parameter: any other count produces a file the reference player rejects.

---

## Usage

**CLI**

```bash
# wav -> SVG payload (exactly the format the official player expects)
python -m codeaudio encode in.wav out.svg --topk 22

# SVG -> wav
python -m codeaudio decode out.svg back.wav

# two files -> lag / correlation / gain / SNR
python -m codeaudio eval ref.wav back.wav
```

`encode` accepts `--hop 512|1024`, `--rate 16000|24000`, `--topk N` (per
channel), `--noise-gain G`, `--no-bands` (harmonic layer only, for inspection)
and `--json out.json`. A stereo input produces one payload per channel;
`decode` turns a two-track SVG back into a stereo wav, and `eval` prints one
line per channel.

**Python**

```python
import codeaudio as ca

x, sr = ca.read_wav("in.wav")                      # mono float64
x = ca.resample(x, sr, 16000)
payload = ca.make_payload(x, hop=1024, topk=22)    # encoder
y = ca.decode(payload)                             # official playback path
ca.write_svg(payload, "out.svg")                   # same payload the official player reads

p2 = ca.parse_svg("out.svg")                       # parse a file back
lag, corr, gain, snr = ca.align(y, ca.decode(p2))  # 0 lag, corr 1.0

# stereo: read both channels, encode each one independently, get (n, 2) back
xs, sr = ca.read_wav("stereo.wav", mono=False)     # (n, 2)
ps = [ca.make_payload(xs[:, c], hop=1024, topk=22) for c in range(2)]
ca.write_svg(ps, "stereo.svg")                     # two tracks, L and R
ys = ca.decode(ca.parse_svg("stereo.svg"))         # (n, 2), decoded separately
```

---

## Limitations

* **16 kHz** sample rate; the effective band is **0–8 kHz**. Nothing above 8 kHz
  exists in this format — a decoder cannot recover it, only invent it.
* **No neural post-processing** anywhere in this repository.
* The SVG we emit contains the payload only. For a mono file it is exactly what
  the *official* player reads (the demo SVGs embed that JavaScript); this repo
  does not vendor the official player code, so use `python -m codeaudio decode`
  to listen to our output. For a stereo file the second track and the `channel`
  attribute are our extension, not something the official player is known to
  accept.
* **The official encoder and model weights were never released.** The encoder
  here (top-K selection, per-block gain, residual band envelope) is our own,
  documented choice; only the decoder side is pinned by the official runtime.
* **Stereo is two independent mono payloads** (see the Stereo section) — no
  joint stereo exists in this format, and that is our container convention,
  not an official feature.
* The demo assets shipped by the official project are **not** included
  (see the licence note at the top); `examples/` holds our own CC-licensed
  examples instead.

**reconstruction metrics: WIP** — this repository publishes **no quality claims**
beyond the decoder-fidelity number above.

---

## Layout

```
codeaudio/core.py      MDCT, quantiser, encoder, decoder          (~212 lines)
codeaudio/svgio.py     SVG / JSON payload serialisation           (~206 lines)
codeaudio/metrics.py   alignment, correlation, SNR                (~40 lines)
codeaudio/io.py        wav read / write / resample                (~50 lines)
codeaudio/__main__.py  encode / decode / eval CLI                 (~113 lines)
tests/test_roundtrip.py  self-test                                (~139 lines)
examples/               15 s stereo music + 10 s mono speech + check_examples.py
ATTRIBUTION.md          licences of the example assets
```

## Topics

`audio-codec` · `mdct` · `qwen-svg` · `llm-audio` · `speech-codec` · `transform-codec`

## Licence

Code: MIT (see `LICENSE`). Official Qwen-SVG assets: all rights reserved by the
Qwen team, obtained from <https://github.com/QwenLM/Qwen-SVG>.
