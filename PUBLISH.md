# Publishing checklist

Nothing has been pushed. Everything below is ready to run by hand.

## 1. Suggested repository identity

| Field | Suggested value |
|---|---|
| name | `qwen-svg-codeaudio` |
| description | `A minimal, faithful reimplementation of CodeAudio — the MDCT-based audio representation used by Qwen-SVG (decoder matches the official demo at r=0.9986 / SNR 25.6 dB)` |
| visibility | public |
| licence | MIT (code only; official Qwen-SVG assets are not redistributed) |

## 2. Topics

```
audio-codec  mdct  qwen-svg  llm-audio  speech-codec  transform-codec
```

## 3. Commands

```bash
# create and push (replace OWNER with the target account/org)
gh repo create OWNER/qwen-svg-codeaudio --public \
  --description "A minimal, faithful reimplementation of CodeAudio — the MDCT-based audio representation used by Qwen-SVG" \
  --source . --remote origin --push

# topics (after the repo exists)
gh repo edit OWNER/qwen-svg-codeaudio \
  --add-topic audio-codec \
  --add-topic mdct \
  --add-topic qwen-svg \
  --add-topic llm-audio \
  --add-topic speech-codec \
  --add-topic transform-codec
```

## 4. Before pushing

- [ ] `python tests/test_roundtrip.py` passes (5 checks, includes stereo)
- [ ] `python examples/check_examples.py` prints `ALL EXAMPLES OK` (music: 2 ch / 15 s; speech: 1 ch / 10 s)
- [ ] open `examples/music.svg` in Chrome and press play — it must sound, offline
- [ ] `git status` shows no `.wav` / `.svg` / `.json` artefacts
- [ ] the README still says `reconstruction metrics: WIP` — do not add quality numbers
- [ ] confirm the licence note at the top of the README (official assets are linked, not vendored)

## 5. Optional

If the paper/report is cited in a release, add the official project link
<https://github.com/QwenLM/Qwen-SVG> to the release notes rather than copying the
technical report into the repo.
