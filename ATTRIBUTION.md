# Attribution

Two example assets are included. Both are freely licensed for redistribution;
the CodeAudio encoder/decoder in this repository is original code (MIT).

---

## `examples/speech.wav` + `examples/speech.svg`

* **Corpus**: LibriTTS (dev-clean), part of the LibriTTS release by Zen et al.
  <https://www.openslr.org/60/>
* **File id**: `2803/154320/2803_154320_000001_000000.wav`
* **Speaker**: LibriTTS speaker `2803`
* **Licence**: Creative Commons Attribution 4.0 International (CC BY 4.0)
  <https://creativecommons.org/licenses/by/4.0/>
* **Modifications**: channel-mixed to mono, resampled to 16 kHz, truncated /
  zero-padded to exactly 10.00 s, stored as 16-bit PCM.
* **`speech.svg`** is a derived encoding of that audio, distributed under the
  same CC BY 4.0 terms.

## `examples/music.wav` + `examples/music.svg`

* **Work**: "Fake Jazz Trio"
* **Author**: Antti Luode
* **Source**: Wikimedia Commons,
  <https://commons.wikimedia.org/wiki/File:Fake_Jazz_Trio_(Antti_Luode).mp3>
* **Licence**: Creative Commons Attribution 3.0 Unported (CC BY 3.0)
  <https://creativecommons.org/licenses/by/3.0/>
* **Modifications**: a 10.00 s excerpt (172.0 s – 182.0 s of the original),
  channel-mixed to mono, resampled to 16 kHz, stored as 16-bit PCM.
* **`music.svg`** is a derived encoding of that audio, distributed under the
  same CC BY 3.0 terms.

---

## Not included

The **Qwen-SVG demo assets** (sample SVG files and MP3s) and the technical report
are **not** distributed here — the official repository has no licence file, so
everything is under the Qwen team's copyright. Obtain them from
<https://github.com/QwenLM/Qwen-SVG>.

**MUSDB18 / MUSDB18-HQ** is under a restricted (non-commercial, application
required) licence and is not redistributed here either. Any experiments on that
dataset must obtain it from the official source.
