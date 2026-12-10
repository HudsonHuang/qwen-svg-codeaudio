/* CodeAudio browser player.
 *
 * Decoder transcribed from codeaudio/core.py, which is the reference
 * implementation in this repository.  It is NOT derived from the official
 * Qwen-SVG player: every step below (MDCT floor, q9 square-law dequantiser,
 * per-block gain, 11-band noise envelope, xorshift32 generator, peak limit)
 * mirrors the Python code line for line.
 *
 * The inverse MDCT is computed with a 2N-point FFT instead of the O(N^2)
 * basis matrix, because 235 frames x 2 channels of the direct form is far
 * too slow in a browser.  The algebra is in imdctCore() below; it is exact
 * up to floating-point rounding (verified against the basis matrix).
 *
 * Self-contained: no external resources, works from file://.
 */
(function (root) {
  "use strict";

  var SVG_NS = "http://www.w3.org/2000/svg";
  var AUDIO_NS = "urn:audio-mdct";
  var BAND_EDGES_HZ = [0, 150, 300, 500, 800, 1200, 1800, 2500, 3500, 4700, 6200];
  var NOISE_SEED = 73421;
  var Q_LEVELS = 9;
  var PEAK_LIMIT = 0.99;

  /* ------------------------------------------------------------------ */
  /* format constants, mirrored from core.py                            */
  /* ------------------------------------------------------------------ */
  function bandEdgesBins(hop, rate) {
    var e = [], i;
    for (i = 0; i < BAND_EDGES_HZ.length; i++) {
      var v = Math.ceil(BAND_EDGES_HZ[i] * 2 * hop / rate - 0.5);
      e.push(Math.max(0, Math.min(hop, v)));
    }
    e.push(hop);
    return e;
  }

  function frameOf(stamp, rate, hop) {
    return Math.round(parseFloat(stamp) * rate / hop);
  }

  /* np.interp with clamped ends, over integer frame indices */
  function interpFrames(xp, fp, count) {
    var out = new Float64Array(count), n = xp.length, i;
    for (i = 0; i < count; i++) {
      if (i <= xp[0]) { out[i] = fp[0]; continue; }
      if (i >= xp[n - 1]) { out[i] = fp[n - 1]; continue; }
      var lo = 0, hi = n - 1;
      while (hi - lo > 1) {
        var mid = (lo + hi) >> 1;
        if (xp[mid] <= i) { lo = mid; } else { hi = mid; }
      }
      var t = (i - xp[lo]) / (xp[hi] - xp[lo]);
      out[i] = fp[lo] + t * (fp[hi] - fp[lo]);
    }
    return out;
  }

  /* ------------------------------------------------------------------ */
  /* FFT and inverse MDCT                                               */
  /* ------------------------------------------------------------------ */
  function makeFft(m) {
    var bits = Math.round(Math.log(m) / Math.LN2);
    var rev = new Uint32Array(m);
    var i, b;
    for (i = 0; i < m; i++) {
      var r = 0;
      for (b = 0; b < bits; b++) { r = (r << 1) | ((i >>> b) & 1); }
      rev[i] = r >>> 0;
    }
    var cosT = new Float64Array(m >> 1), sinT = new Float64Array(m >> 1);
    for (i = 0; i < (m >> 1); i++) {
      cosT[i] = Math.cos(2 * Math.PI * i / m);
      sinT[i] = Math.sin(2 * Math.PI * i / m);
    }
    /* forward (sign=+1) transform: X[j] = sum_k x[k] exp(+2*pi*i*j*k/m) */
    return function fft(re, im, sign) {
      var t, tmp, size, half, step, start, k, a, c, wr, wi, tr, ti;
      for (i = 0; i < m; i++) {
        t = rev[i];
        if (t > i) {
          tmp = re[i]; re[i] = re[t]; re[t] = tmp;
          tmp = im[i]; im[i] = im[t]; im[t] = tmp;
        }
      }
      for (size = 2; size <= m; size <<= 1) {
        half = size >> 1;
        step = m / size;
        for (start = 0; start < m; start += size) {
          for (k = 0; k < half; k++) {
            wr = cosT[k * step];
            wi = sign * sinT[k * step];
            a = start + k;
            c = a + half;
            tr = wr * re[c] - wi * im[c];
            ti = wr * im[c] + wi * re[c];
            re[c] = re[a] - tr;
            im[c] = im[a] - ti;
            re[a] += tr;
            im[a] += ti;
          }
        }
      }
    };
  }

  function window2n(n) {
    var w = new Float64Array(2 * n), j;
    for (j = 0; j < 2 * n; j++) { w[j] = Math.sin(Math.PI * (j + 0.5) / (2 * n)); }
    return w;
  }

  /* Windowed inverse MDCT of one frame, written into out (length 2N):
   *
   *   x[j] = w[j] * sum_k A[k] cos[(pi/N)(j + 1/2 + N/2)(k + 1/2)]
   *        = w[j] * Re{ e^{i*phi_j/2} * sum_k A[k] e^{i*phi_j*k} },
   *   phi_j = (pi/N)(j + 1/2) + pi/2.
   *
   * The inner sum is a 2N-point DFT of  C[k] = A[k] e^{i*pi*k/2} e^{i*pi*k/(2N)}
   * (zero padded), evaluated with the +1 sign convention.  Cost is
   * O(N log N) instead of O(N^2).
   */
  function imdctCore(A, n, w, fft, re, im, out) {
    var k, j, ak, a1, a2, c1, s1, c2, s2, th, c, s;
    for (k = 0; k < n; k++) {
      ak = A[k];
      a1 = Math.PI * k / 2;
      a2 = Math.PI * k / (2 * n);
      c1 = Math.cos(a1); s1 = Math.sin(a1);
      c2 = Math.cos(a2); s2 = Math.sin(a2);
      re[k] = ak * (c1 * c2 - s1 * s2);
      im[k] = ak * (c1 * s2 + s1 * c2);
    }
    for (k = n; k < 2 * n; k++) { re[k] = 0; im[k] = 0; }
    fft(re, im, 1);
    for (j = 0; j < 2 * n; j++) {
      th = Math.PI / (2 * n) * (j + 0.5 + n / 2);
      c = Math.cos(th); s = Math.sin(th);
      out[j] = w[j] * (c * re[j] - s * im[j]);
    }
  }

  /* ------------------------------------------------------------------ */
  /* SVG payload -> samples                                             */
  /* ------------------------------------------------------------------ */
  function parseTrack(el) {
    var rate = Number(el.getAttribute("rate"));
    var samples = Number(el.getAttribute("samples"));
    var m = /-h(\d+)-q9-legacybg/.exec(el.getAttribute("profile") || "");
    if (!m) { throw new Error("unsupported profile: " + el.getAttribute("profile")); }
    var hop = Number(m[1]);
    var nFrames = Math.ceil(samples / hop) + 1;
    var Q = new Int8Array(nFrames * hop);
    var gain = new Float64Array(nFrames);
    var rows = el.getElementsByTagNameNS(AUDIO_NS, "cosine"), i, c;
    for (i = 0; i < rows.length; i++) {
      var row = rows[i];
      var fr = frameOf(row.getAttribute("at"), rate, hop);
      var base = Number((row.parentNode && row.parentNode.getAttribute("gainDb")) || 0);
      var off = Number(row.getAttribute("gainOffsetDb") || 0);
      gain[fr] = base + off;
      var bins = row.getAttribute("bins") || "";
      if (!bins) { continue; }
      var chunks = bins.split(/\s+/);
      for (c = 0; c < chunks.length; c++) {
        if (!chunks[c]) { continue; }
        var colon = chunks[c].indexOf(":");
        var first = parseInt(chunks[c].slice(0, colon), 10);
        var vals = chunks[c].slice(colon + 1).split(",");
        for (var v = 0; v < vals.length; v++) {
          Q[fr * hop + first + v] = parseInt(vals[v], 10);
        }
      }
    }
    var bandEls = el.getElementsByTagNameNS(AUDIO_NS, "band");
    var bands = new Array(bandEls.length), b;
    for (b = 0; b < bandEls.length; b++) {
      var knots = (bandEls[b].getAttribute("knots") || "").split(/\s+/);
      var kx = [], ky = [];
      for (i = 0; i < knots.length; i++) {
        if (!knots[i]) { continue; }
        var pair = knots[i].split(":");
        kx.push(frameOf(pair[0], rate, hop));
        ky.push(Number(pair[1]));
      }
      bands[b] = interpFrames(kx, ky, nFrames);
    }
    return {
      rate: rate, hop: hop, samples: samples, nFrames: nFrames,
      Q: Q, gain: gain, bands: bands,
      noiseGain: Number(el.getAttribute("noiseGain") || 0.5)
    };
  }

  function decodeTrack(t) {
    var hop = t.hop, n = t.samples, T = t.nFrames, rate = t.rate;
    var A = new Float64Array(hop);
    var out = new Float64Array(T * hop + 2 * hop);
    var w = window2n(hop);
    var fft = makeFft(2 * hop);
    var re = new Float64Array(2 * hop), im = new Float64Array(2 * hop);
    var frame = new Float64Array(2 * hop);
    var edges = bandEdgesBins(hop, rate);
    var seed = NOISE_SEED >>> 0;
    var tt, k, bi, kk, j, q, g, scale, base;

    for (tt = 0; tt < T; tt++) {
      g = t.gain[tt];
      scale = Math.pow(10, g / 20);
      base = tt * hop;
      for (k = 0; k < hop; k++) {
        q = t.Q[base + k];
        A[k] = q === 0 ? 0 : (q < 0 ? -1 : 1) * scale * Math.pow(Math.abs(q) / Q_LEVELS, 2);
      }
      if (t.bands && t.bands.length) {
        for (bi = 0; bi < t.bands.length; bi++) {
          var gdb = t.bands[bi][tt];
          var amp = gdb <= -100 ? 0 : t.noiseGain * Math.pow(10, gdb / 20) * Math.sqrt(3);
          for (kk = edges[bi]; kk < edges[bi + 1]; kk++) {
            if (A[kk] !== 0) { continue; }
            seed = (seed ^ ((seed << 13) >>> 0)) >>> 0;
            seed = (seed ^ (seed >>> 17)) >>> 0;
            seed = (seed ^ ((seed << 5) >>> 0)) >>> 0;
            A[kk] = amp * (seed / 2147483648 - 1);
          }
        }
      }
      imdctCore(A, hop, w, fft, re, im, frame);
      for (j = 0; j < 2 * hop; j++) { out[base + j] += frame[j]; }
    }

    var y = out.subarray(hop, hop + n);
    var peak = 0, i, av;
    for (i = 0; i < n; i++) { av = Math.abs(y[i]); if (av > peak) { peak = av; } }
    var limit = peak > PEAK_LIMIT ? PEAK_LIMIT / peak : 1;
    var pcm = new Float32Array(n);
    for (i = 0; i < n; i++) { pcm[i] = y[i] * limit; }
    return pcm;
  }

  /* The official samples keep the track as markup inside a CDATA text node
   * (`<metadata id="av-export-audio">`), where the browser sees text, not
   * elements.  Fall back to parsing that text when no track element exists. */
  function trackElements(rootEl) {
    var el = rootEl || document.documentElement;
    var list = el.getElementsByTagNameNS(AUDIO_NS, "audio");
    if (!list.length) { list = el.getElementsByTagName("audio"); }
    if (list.length) { return Array.prototype.slice.call(list); }
    var metas = el.getElementsByTagNameNS(SVG_NS, "metadata");
    for (var i = 0; i < metas.length; i++) {
      if (metas[i].getAttribute("id") !== "av-export-audio") { continue; }
      try {
        var doc = new DOMParser().parseFromString(metas[i].textContent || "", "application/xml");
        var inner = doc.getElementsByTagNameNS(AUDIO_NS, "audio");
        if (inner.length) { return Array.prototype.slice.call(inner); }
      } catch (e) { /* not a parseable payload: try the next metadata block */ }
    }
    return [];
  }

  function decodeSvg(rootEl) {
    var els = trackElements(rootEl);
    if (!els.length) { throw new Error("no <audio> track found in this SVG"); }
    return els.map(function (el) { return decodeTrack(parseTrack(el)); });
  }

  /* ------------------------------------------------------------------ */
  /* public surface (also used by the headless verification harness)    */
  /* ------------------------------------------------------------------ */
  var api = {
    bandEdgesBins: bandEdgesBins,
    parseTrack: parseTrack,
    decodeTrack: decodeTrack,
    decodeSvg: decodeSvg
  };
  /* one-shot windowed IMDCT of a coefficient frame, for numerical checks */
  api.imdct = function (A) {
    var n = A.length;
    var out = new Float64Array(2 * n);
    imdctCore(A, n, window2n(n), makeFft(2 * n),
              new Float64Array(2 * n), new Float64Array(2 * n), out);
    return out;
  };
  root.codeaudio = api;

  if (typeof document === "undefined" || !document.documentElement) { return; }

  /* ------------------------------------------------------------------ */
  /* playback                                                           */
  /* ------------------------------------------------------------------ */
  var svg = document.documentElement;

  function byId(id) { return document.getElementById(id); }

  function fmt(sec) {
    var s = Math.max(0, Math.floor(sec));
    return Math.floor(s / 60) + ":" + ("0" + (s % 60)).slice(-2);
  }

  function b64(f32) {
    var u8 = new Uint8Array(f32.buffer, f32.byteOffset, f32.byteLength);
    var parts = [], CH = 0x8000, i;
    for (i = 0; i < u8.length; i += CH) {
      parts.push(String.fromCharCode.apply(null, u8.subarray(i, i + CH)));
    }
    return btoa(parts.join(""));
  }

  /* ?dump=1 : decode now and publish the PCM as a <desc>, for testing */
  function writeDump() {
    var t0 = root.performance ? root.performance.now() : Date.now();
    var chans = decodeSvg(svg);
    var ms = (root.performance ? root.performance.now() : Date.now()) - t0;
    var head = trackElements(svg)[0];
    var rate = Number(head.getAttribute("rate"));
    /* also exercise the Web Audio path: one buffer, one channel per track */
    var buffer = null;
    try {
      var AC = root.AudioContext || root.webkitAudioContext;
      var ctx = new AC();
      var buf = ctx.createBuffer(chans.length, chans[0].length, rate);
      for (var i = 0; i < chans.length; i++) { buf.copyToChannel(chans[i], i); }
      buffer = {
        channels: buf.numberOfChannels,
        length: buf.length,
        rate: buf.sampleRate,
        state: ctx.state
      };
      if (ctx.close) { ctx.close(); }
    } catch (e) {
      buffer = { error: String(e) };
    }
    var desc = document.createElementNS(SVG_NS, "desc");
    desc.setAttribute("id", "codeaudio-dump");
    desc.textContent = JSON.stringify({
      rate: rate,
      samples: chans[0].length,
      channels: chans.length,
      decode_ms: Math.round(ms * 100) / 100,
      audio_buffer: buffer,
      pcm: chans.map(b64)
    });
    svg.appendChild(desc);
  }

  function wirePlayer() {
    var btn = byId("cc-play");
    if (!btn) { return; }
    var iconPlay = byId("cc-icon-play");
    var iconPause = byId("cc-icon-pause");
    var progress = byId("cc-progress");
    var timeLabel = byId("cc-time");
    var ctx = null, src = null, buffer = null;
    var startedAt = 0, offset = 0, playing = false, duration = 0;

    function context() {
      if (!ctx) {
        var AC = root.AudioContext || root.webkitAudioContext;
        if (!AC) { throw new Error("Web Audio is unavailable in this browser"); }
        ctx = new AC();
      }
      return ctx;
    }

    function setUi(on) {
      if (iconPlay) { iconPlay.style.display = on ? "none" : ""; }
      if (iconPause) { iconPause.style.display = on ? "" : "none"; }
    }

    function show(t) {
      if (progress) {
        progress.setAttribute("width", (280 * Math.min(1, t / duration)).toFixed(2));
      }
      if (timeLabel) { timeLabel.textContent = fmt(t) + " / " + fmt(duration); }
    }

    function tick() {
      if (!playing) { return; }
      var t = Math.min(ctx.currentTime - startedAt, duration);
      show(t);
      if (t < duration) { requestAnimationFrame(tick); }
    }

    function prepare() {
      if (buffer) { return buffer; }
      var els = trackElements(svg);
      var rate = Number(els[0].getAttribute("rate"));
      var chans = decodeSvg(svg);
      duration = chans[0].length / rate;
      buffer = context().createBuffer(chans.length, chans[0].length, rate);
      for (var i = 0; i < chans.length; i++) { buffer.copyToChannel(chans[i], i); }
      show(0);
      return buffer;
    }

    function play() {
      var c = context();
      if (c.resume) { c.resume(); }
      var buf = prepare();
      src = c.createBufferSource();
      src.buffer = buf;
      src.connect(c.destination);
      src.onended = function () {
        if (!playing) { return; }
        playing = false;
        offset = 0;
        setUi(false);
        show(0);
      };
      src.start(0, offset);
      startedAt = c.currentTime - offset;
      playing = true;
      setUi(true);
      tick();
    }

    function pause() {
      if (!playing) { return; }
      playing = false;
      offset = Math.min(ctx.currentTime - startedAt, duration);
      if (src) {
        try { src.stop(); } catch (e) { /* already stopped */ }
        src = null;
      }
      setUi(false);
      show(offset);
    }

    btn.addEventListener("click", function () {
      if (playing) { pause(); } else { play(); }
    });
    setUi(false);
  }

  function boot() {
    var wantDump = /[?&]dump=1(&|$)/.test(root.location.search || "");
    try {
      wirePlayer();
      svg.setAttribute("data-player-ready", "1");
    } catch (e) {
      var t = byId("cc-time");
      if (t) { t.textContent = "player error: " + e.message; }
    }
    if (wantDump) { writeDump(); }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})(typeof globalThis !== "undefined" ? globalThis : this);
