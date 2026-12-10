# codeaudio

An **unofficial** reimplementation of **CodeAudio**, the audio representation
introduced in **Qwen-SVG**. Not affiliated with or endorsed by the Qwen team.

**Official**

- Repository — [QwenLM/Qwen-SVG](https://github.com/QwenLM/Qwen-SVG)
- Demo — [蜡笔小新 (Crayon Shin-chan) encoded SVG](https://ofasys-vgen-shanghai.oss-cn-shanghai.aliyuncs.com/qwen-svg/tmp/shinchan-20261210T080258Z/%E8%9C%A1%E7%AC%94%E5%B0%8F%E6%96%B0.svg?OSSAccessKeyId=LTAI5t9A9sgMbfwc31wizxYZ&Expires=1828425778&Signature=HG9Ke4drNmB0MXMUgFrHx368WFI%3D) ·
  [the MP3 they decoded it to](https://ofasys-vgen-shanghai.oss-cn-shanghai.aliyuncs.com/qwen-svg/tmp/shinchan-20261210T080258Z/%E8%9C%A1%E7%AC%94%E5%B0%8F%E6%96%B0.mp3?OSSAccessKeyId=LTAI5t9A9sgMbfwc31wizxYZ&Expires=1828425779&Signature=Jtdjvecn7KtlwJEdgrn%2B3JcicWY%3D)

**Reimplemented examples**

- Speech, mono 10 s — [listen](examples/speech.wav) · [SVG](examples/speech.svg)
- Music, stereo 15 s — [listen](examples/music_16k_stereo.wav) · [SVG](examples/music.svg)

## What it is

CodeAudio stores audio as **MDCT coefficients written as readable code**: per
frame a few frequency bins with small signed integers, plus a coarse band-noise
envelope that fills the bins that were dropped. A short decoder turns that back
into a waveform — no neural network anywhere.

This repository is only that round-trip: an encoder, the official playback path,
and the two-file comparison that shows the decoder is faithful.

```bash
pip install -r requirements.txt
python tests/test_roundtrip.py        # ~2 s, no downloads needed
```

## Accuracy

**Our decoder, fed the official demo SVG, reproduces the official demo MP3 at
sample-wise correlation 0.9986 and SNR 25.6 dB.**

Integer lag alignment plus a least-squares gain, Pearson *r* on the overlap. The
residual is MP3 loss plus the 576-sample encoder delay. No neural post-processing.

```bash
python -m codeaudio decode official-demo.svg ours.wav
python -m codeaudio eval  official-demo.mp3.wav ours.wav
# -> lag=576 samples   corr=0.9986   gain=0.9985   snr=25.6 dB
```

## Usage

```bash
python -m codeaudio encode in.wav out.svg --topk 22     # wav -> SVG payload
python -m codeaudio decode out.svg back.wav            # SVG -> wav
python -m codeaudio eval  ref.wav back.wav             # lag / corr / gain / SNR
python -m codeaudio encode in.wav out.svg --player     # embed a browser player
```

`encode` also takes `--hop 512|1024`, `--rate 16000|24000`, `--noise-gain G`,
`--no-bands` and `--json out.json`. A stereo input yields one payload per channel.

## Examples

| example | audio | encoder setting |
|---|---|---|
| music | 15.00 s stereo @ 16 kHz — “24 Ton Elephant (ft The.Spirit.Of.Light)” by Kaer_Trouz (ccMixter), CC BY 3.0 | `--topk 96` per channel |
| speech | 10.00 s mono @ 16 kHz — LibriTTS `2803_154320_000001_000000`, CC BY 4.0 | `--topk 48` |

Both SVGs **embed a self-contained player**: open the file in a browser and press
play. No server, no network, no external assets. The player is ours — written
from `codeaudio/core.py`, not copied from the official project (which ships no
licence). It matches the Python decoder sample for sample (corr 1.0; the 15 s
stereo file decodes in ~80 ms) and uses a 2N-point FFT inverse MDCT.

Licences and required attribution: [`ATTRIBUTION.md`](ATTRIBUTION.md).

## Stereo

Left and right are **two fully independent payloads** in one SVG
(`channel="L"` / `"R"`), decoded separately and interleaved. Bitrate doubles
exactly; no mid/side, no joint coding. This container is our convention — the
official format defines no stereo, and every official sample is mono.

## Format

| | |
|---|---|
| sample rate | 16000 Hz, or 24000 |
| hop | 1024 samples = 64 ms, or 512 |
| window | 2 × hop, Princen-Bradley sine, 50 % overlap |
| quantiser | `q9` — integers −9…9, 19 levels, square law (≈4.3 bit) |
| dequantiser | `a = sign(q)·10^(g/20)·(|q|/9)²` |
| gain | one integer dB per 16 frames; block peak maps to `|q| = 9` |
| noise layer | 11 bands, `noiseGain = 0.5`, xorshift32 seed 73421, 24 knots per band |
| ceiling | peak-limited to 0.99 |

`q9` is a **literal** in the official profile regex
(`^mdct-r(16000|24000)-h(\d+)-q9-legacybg$`), so coefficient precision is not
adjustable — a file with another quantiser is rejected by the official player.
`--noise-gain` is the only free scalar in the format. The band count is fixed at
11 by the official decoder and is deliberately not a parameter.

## Benchmark

WIP.

## Limitations

* **16 kHz**; effective band **0–8 kHz**. Nothing above 8 kHz exists in this
  format, so a decoder cannot recover it.
* **No neural post-processing** anywhere in this repository.
* **The official encoder and weights were never released.** The encoder here is
  our own documented choice; only the decoder side is pinned by the official
  runtime.
* **The stereo container is ours**, not something the official runtime defines.
* **The browser player is ours** — verified against our Python decoder, not
  against the official player on hand-edited files.
* Official demo assets are linked, not redistributed. Those links are time-signed
  and may rotate; the canonical list lives in the official README.

## Licence

Code: MIT (see `LICENSE`). Official Qwen-SVG assets: all rights reserved by the
Qwen team.
