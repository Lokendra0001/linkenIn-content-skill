/* Motion kit for LinkedIn news videos (HyperFrames + GSAP). Deterministic: every helper only adds tweens to the
 * paused timeline it is given, at absolute times in seconds. No timers, no randomness, no network.
 *
 *   <link rel="stylesheet" href="assets/kit/kit.css"><script src="assets/kit/kit.js"></script>
 *   const tl = gsap.timeline({paused: true});
 *   K.background(tl, 0, TOTAL);  K.enter(tl, "#scene-01", 0, "rise");  K.title(tl, "#s1 .k-title", 0.3); ...
 *
 * Craft rules baked in (hyperframes references/motion.md): arrivals land on long-tailed eases, exits are ~45%
 * shorter, elements overlap by 30-50%, a landed title holds dead still while the camera or the world moves.
 */
(function () {
  const $ = (s, root) => (typeof s === "string" ? Array.from((root || document).querySelectorAll(s)) : [].concat(s));
  const one = (s) => (typeof s === "string" ? document.querySelector(s) : s);

  // Split an element's text into word spans once (static markup for the timeline; ids stay stable).
  function splitWords(el) {
    if (!el || el.dataset.kSplit) return $(".k-w", el);
    const walk = (node) => {
      Array.from(node.childNodes).forEach((n) => {
        if (n.nodeType === 3) {
          const frag = document.createDocumentFragment();
          n.textContent.split(/(\s+)/).forEach((part) => {
            if (!part) return;
            if (/^\s+$/.test(part)) frag.appendChild(document.createTextNode(part));
            else { const w = document.createElement("span"); w.className = "k-w"; w.textContent = part; frag.appendChild(w); }
          });
          n.replaceWith(frag);
        } else if (n.nodeType === 1 && !n.classList.contains("k-w")) walk(n);
      });
    };
    walk(el); el.dataset.kSplit = "1";
    return $(".k-w", el);
  }

  const K = {
    /* The living world behind every scene: soft colour fields drift and a fine grid slides slowly. It is the
       continuous motion, so titles can land and hold still. */
    background(tl, start, total) {
      $(".k-blob").forEach((b, i) => {
        const d = [1, -1, 1][i % 3];
        tl.fromTo(b, { x: -60 * d, y: 40 * d, scale: 1 }, { x: 80 * d, y: -70 * d, scale: 1.25, duration: total, ease: "sine.inOut" }, start);
      });
      $(".k-grid").forEach((g) => tl.fromTo(g, { y: 0 }, { y: -120, duration: total, ease: "none" }, start));
      return K;
    },

    /* A scene arrives. kinds: rise (default), push (from the right), zoom (from slightly large), iris (circle
       from a point), wipe (a coloured panel sweeps across and reveals). */
    enter(tl, scene, t, kind = "rise", opts = {}) {
      const el = one(scene);
      const inner = el.querySelector(".k-inner") || el;
      if (kind === "push") tl.fromTo(inner, { xPercent: 100 }, { xPercent: 0, duration: 0.7, ease: "power4.out" }, t);
      else if (kind === "zoom") tl.fromTo(inner, { scale: 1.18, opacity: 0, filter: "blur(14px)" }, { scale: 1, opacity: 1, filter: "blur(0px)", duration: 0.65, ease: "expo.out" }, t);
      else if (kind === "iris") tl.fromTo(inner, { clipPath: `circle(0% at ${opts.at || "50% 50%"})` }, { clipPath: `circle(150% at ${opts.at || "50% 50%"})`, duration: 0.6, ease: "power3.inOut" }, t);
      else if (kind === "wipe") {
        const p = el.querySelector(".k-wipe");
        if (p) tl.fromTo(p, { xPercent: -101 }, { xPercent: 0, duration: 0.32, ease: "power3.in" }, t - 0.32)
                 .to(p, { xPercent: 101, duration: 0.42, ease: "power3.out" }, t);
        tl.fromTo(inner, { opacity: 0 }, { opacity: 1, duration: 0.01 }, t);
      } else tl.fromTo(inner, { y: 90, opacity: 0 }, { y: 0, opacity: 1, duration: 0.7, ease: "expo.out" }, t);
      return K;
    },

    /* A scene leaves (shorter than its entrance). kinds: up, left, zoom (accelerates through the camera), fade. */
    exit(tl, scene, t, kind = "up") {
      const inner = one(scene).querySelector(".k-inner") || one(scene);
      const to = { up: { y: -80, opacity: 0 }, left: { xPercent: -100 }, zoom: { scale: 1.35, opacity: 0, filter: "blur(10px)" }, fade: { opacity: 0 } }[kind];
      tl.to(inner, { ...to, duration: 0.38, ease: "power3.in" }, t);
      return K;
    },

    /* The camera: a slow push-in and drift on the scene's stage while the content holds (2-3% scale). */
    camera(tl, stage, t, dur, { scale = 1.06, x = -24, y = -12 } = {}) {
      tl.fromTo(one(stage), { scale: 1, x: 0, y: 0 }, { scale, x, y, duration: dur, ease: "power1.inOut" }, t);
      return K;
    },

    /* Kinetic headline: per word from blur and transparent to sharp, 0.07 s apart; then it holds still.
       style: blur (default), ink (grey to ink), slot (words rise out of a mask). Words inside .k-mark get the
       accent highlighter, which sweeps in after the words land. */
    title(tl, el, t, style = "blur") {
      const words = splitWords(one(el));
      if (style === "ink") tl.fromTo(words, { color: "var(--k-faint)" }, { color: "var(--k-ink)", duration: 0.2, stagger: 0.08, ease: "none" }, t);
      else if (style === "slot") tl.fromTo(words, { yPercent: 110, opacity: 0 }, { yPercent: 0, opacity: 1, duration: 0.6, stagger: 0.06, ease: "expo.out" }, t);
      else tl.fromTo(words, { opacity: 0, filter: "blur(8px)" }, { opacity: 1, filter: "blur(0px)", duration: 0.18, stagger: 0.07, ease: "power2.out" }, t);
      $(".k-mark", one(el)).forEach((m) => {
        const bar = m.querySelector(".k-mark-bar");
        if (bar) tl.fromTo(bar, { scaleX: 0 }, { scaleX: 1, duration: 0.45, ease: "power3.inOut" }, t + words.length * 0.07 + 0.1);
      });
      return K;
    },

    /* Elements arrive one after another, overlapping (rise, pop, left, right, fade). */
    stagger(tl, targets, t, kind = "rise", gap = 0.12) {
      const from = { rise: { y: 50, opacity: 0 }, pop: { scale: 0.6, opacity: 0 }, left: { x: -80, opacity: 0 }, right: { x: 80, opacity: 0 }, fade: { opacity: 0 } }[kind];
      const ease = kind === "pop" ? "back.out(1.6)" : "expo.out";
      tl.fromTo($(targets), from, { y: 0, x: 0, scale: 1, opacity: 1, duration: 0.6, stagger: gap, ease }, t);
      return K;
    },

    /* A picture enters through a mask (wipe from a side, or a circle) and keeps a slow push (Ken Burns), so it is
       never a still. Put the <img> inside .k-photo > .k-photo-in. */
    picture(tl, frame, t, dur, { from = "left", push = 1.12 } = {}) {
      const f = one(frame), img = f.querySelector("img, .k-photo-in");
      const clip = { left: ["inset(0 100% 0 0 round 28px)", "inset(0 0% 0 0 round 28px)"], up: ["inset(100% 0 0 0 round 28px)", "inset(0% 0 0 0 round 28px)"],
                     circle: ["circle(0% at 50% 50%)", "circle(75% at 50% 50%)"] }[from];
      tl.fromTo(f, { clipPath: clip[0] }, { clipPath: clip[1], duration: 0.8, ease: "expo.inOut" }, t);
      if (img) tl.fromTo(img, { scale: push }, { scale: 1, duration: dur, ease: "power1.out" }, t);
      return K;
    },

    /* A real photo behind the scene: it opens through a soft iris and drifts the whole scene long (Ken Burns with a
       slow pan), so the photo itself is never a still. Put <img> inside .k-backdrop as the first child of .k-inner. */
    backdrop(tl, el, t, dur, { push = 1.18, pan = -40, fade = true } = {}) {
      const b = one(el), img = b.querySelector("img");
      if (fade) tl.fromTo(b, { opacity: 0 }, { opacity: 1, duration: 0.6, ease: "power2.out" }, t); // no fade at 0 s: frame 0 is the thumbnail
      if (img) tl.fromTo(img, { scale: push, x: 0 }, { scale: 1.02, x: pan, duration: dur, ease: "none" }, t);
      return K;
    },

    /* A number counts up (or down) to its value, then holds. fmt: {decimals, prefix, suffix, sep}. */
    count(tl, el, t, to, { from = 0, dur = 1.4, decimals = 0, prefix = "", suffix = "", sep = "," } = {}) {
      const e = one(el), o = { v: from };
      const show = (v) => { const s = v.toFixed(decimals).replace(/\B(?=(\d{3})+(?!\d))/g, sep); e.textContent = prefix + s + suffix; };
      show(from);
      tl.to(o, { v: to, duration: dur, ease: "power3.out", onUpdate: () => show(o.v) }, t);
      return K;
    },

    /* SVG strokes draw themselves (lines, arrows, chart lines, rings). */
    draw(tl, paths, t, dur = 1, gap = 0.1) {
      $(paths).forEach((p, i) => {
        const len = p.getTotalLength ? p.getTotalLength() : 1000;
        p.style.strokeDasharray = len;
        tl.fromTo(p, { strokeDashoffset: len }, { strokeDashoffset: 0, duration: dur, ease: "power2.inOut" }, t + i * gap);
      });
      return K;
    },

    /* Bars grow from their base, one after another (set each bar's final size in CSS). */
    bars(tl, bars, t, { axis = "y", gap = 0.12 } = {}) {
      const prop = axis === "y" ? "scaleY" : "scaleX";
      tl.fromTo($(bars), { [prop]: 0 }, { [prop]: 1, duration: 0.9, stagger: gap, ease: "expo.out" }, t);
      return K;
    },

    /* A brand logo lands on its card, and a light sweep crosses it once. */
    logo(tl, card, t) {
      const c = one(card);
      tl.fromTo(c, { scale: 0.7, opacity: 0, y: 30 }, { scale: 1, opacity: 1, y: 0, duration: 0.7, ease: "back.out(1.7)" }, t);
      const s = c.querySelector(".k-shine");
      if (s) tl.fromTo(s, { xPercent: -160 }, { xPercent: 260, duration: 0.9, ease: "power2.inOut" }, t + 0.45);
      return K;
    },

    /* A punch-in on one element to point at it (a scale bump on a wrapper, then back). */
    punch(tl, el, t, amount = 1.08) {
      tl.fromTo(one(el), { scale: 1 }, { scale: amount, duration: 0.25, ease: "power3.out" }, t)
        .to(one(el), { scale: 1, duration: 0.5, ease: "power2.inOut" }, t + 0.25);
      return K;
    },

    /* Captions from media.json chunks: [{text, start, end, words:[{text,start,end}]}]. One chunk on screen at a
       time, big, the spoken word lit in the accent colour and lifted slightly. Written into `box` once. */
    captions(tl, box, chunks) {
      const b = one(box);
      chunks.forEach((c, i) => {
        const g = document.createElement("div");
        g.className = "k-cap"; g.id = `k-cap-${i}`;
        let words = c.words && c.words.length ? c.words : null;
        if (!words) {                                   // no word timings: spread the chunk's words by length
          const parts = c.text.split(/\s+/).filter(Boolean), total = parts.reduce((a, w) => a + w.length + 1, 0);
          let at = c.start; words = parts.map((w) => { const d = (c.end - c.start) * (w.length + 1) / total; const r = { text: w, start: at, end: at + d }; at += d; return r; });
        }
        words.forEach((w, j) => { const s = document.createElement("span"); s.className = "k-cw"; s.id = `k-cap-${i}-${j}`; s.textContent = w.text; g.appendChild(s); g.appendChild(document.createTextNode(" ")); });
        b.appendChild(g);
        tl.fromTo(g, { opacity: 0, y: 24, scale: 0.96 }, { opacity: 1, y: 0, scale: 1, duration: 0.18, ease: "power3.out" }, c.start);
        tl.to(g, { opacity: 0, y: -12, duration: 0.12, ease: "power2.in" }, Math.max(c.start + 0.2, c.end - 0.12));
        words.forEach((w, j) => {
          tl.fromTo(`#k-cap-${i}-${j}`, { color: "var(--k-cap-ink)", y: 0 }, { color: "var(--k-accent)", y: -4, duration: 0.08, ease: "power2.out" }, w.start)
            .to(`#k-cap-${i}-${j}`, { color: "var(--k-cap-ink)", y: 0, duration: 0.12 }, Math.max(w.start + 0.1, w.end));
        });
      });
      return K;
    },

    /* The thin progress line at the top: it fills over the content, so a viewer knows how long is left. */
    progress(tl, bar, start, dur) {
      tl.fromTo(one(bar), { scaleX: 0 }, { scaleX: 1, duration: dur, ease: "none" }, start);
      return K;
    },

    /* A short source line, shown once for ~2.5 s where its fact first appears. */
    source(tl, el, t, hold = 2.5) {
      tl.fromTo(one(el), { opacity: 0, y: 10 }, { opacity: 1, y: 0, duration: 0.35, ease: "power2.out" }, t)
        .to(one(el), { opacity: 0, duration: 0.3 }, t + hold);
      return K;
    },
  };
  window.K = K;
})();
