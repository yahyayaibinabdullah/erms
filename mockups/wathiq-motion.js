(() => {
  'use strict';

  const blue = '#268bd2', sky = '#69b4df', amber = '#f1b642', white = '#ffffff';
  const turn = 2 * Math.PI;
  const {sin, cos} = Math;
  const clamp = n => Math.max(0, Math.min(1, n));

  function polygon(points) {
    const path = new Path2D();
    for (const [x, y] of points) path.lineTo(x, y);
    path.closePath();
    return path;
  }

  function fill(c, path, color, opacity) {
    c.globalAlpha = opacity;
    c.fillStyle = color;
    c.fill(path);
  }

  function line(c, path, color, opacity, width = 1) {
    c.globalAlpha = opacity;
    c.strokeStyle = color;
    c.lineWidth = width;
    c.stroke(path);
  }

  // Each design prepares its fixed geometry again only when the size changes.
  function tides(c, w, h, small) {
    const count = small ? 8 : 28;
    const pitch = Math.min(h, w * .85);
    const depth = small ? h * 1.35 : pitch;
    const bottom = small ? h * .77 : h - depth * .15;
    const dye = c.createLinearGradient(0, 0, w, 0);
    dye.addColorStop(0, blue);
    dye.addColorStop(.45, sky);
    dye.addColorStop(.7, blue);
    dye.addColorStop(1, sky);

    function swell(t, width) {
      // Each thread has two cubic curves with a common tangent.
      const crest = width * (.34 + .072 * sin(t * .39));
      const lift = sin(t * .54) * .075;
      const reach = cos(t * .32) * .05;
      const thread = (path, p, reverse) => {
        const start = bottom + depth * (-.46 + .51 * p + lift);
        const low = bottom + depth * (.12 - .31 * p + reach);
        const end = bottom + depth * (.48 - .53 * p - lift);
        const x1 = width * (.12 + .09 * p);
        const y1 = start + depth * (.46 - 1.31 * p + reach);
        const dx = crest * (.41 + .23 * p);
        const dy = depth * (.07 + .38 * p + lift);
        const x2 = width * (.74 - .13 * p);
        const y2 = end + depth * (-.85 + 1.11 * p - reach);
        if (reverse) {
          path.lineTo(width, end);
          path.bezierCurveTo(x2, y2, crest + dx, low + dy, crest, low);
          path.bezierCurveTo(crest - dx, low - dy, x1, y1, 0, start);
        } else {
          path.moveTo(0, start);
          path.bezierCurveTo(x1, y1, crest - dx, low - dy, crest, low);
          path.bezierCurveTo(crest + dx, low + dy, x2, y2, width, end);
        }
      };
      const band = (a, b, color, strength) => {
        const path = new Path2D();
        thread(path, a, false);
        thread(path, b, true);
        path.closePath();
        fill(c, path, color, strength);
      };
      band(-.09, 1.1, dye, .095);
      band(.18, .64, white, .48);
      band(.76, 1.08, sky, .24);
      for (let i = 0; i <= count; i++) {
        const path = new Path2D();
        thread(path, i / count, false);
        line(c, path, dye, .17 + .36 * (.5 + .5 * sin(i * .42 - t * .83)), .96);
      }
      const edge = new Path2D();
      thread(edge, 1.1, false);
      line(c, edge, white, .85, 1.4);
      const gold = new Path2D();
      thread(gold, -.13 + .1 * sin(t * .41), false);
      line(c, gold, amber, .78, small ? 1 : 1.5);
      const light = c.createLinearGradient(0, 0, w, 0);
      const x = .5 + .46 * sin(t * .32);
      light.addColorStop(Math.max(0, x - .12), amber + '00');
      light.addColorStop(x, amber);
      light.addColorStop(Math.min(1, x + .12), amber + '00');
      line(c, gold, light, 1, small ? 2 : 3);
    }

    return t => {
      swell(t, w * 1.04);
      if (small) return;
      c.translate(w, h);
      c.rotate(Math.PI);
      swell(t * .78 + 9.4, w * 1.31);
    };
  }

  function rosettes(c, w, h, small) {
    const unit = small ? 39 : Math.min(107, Math.max(58, Math.min(w * .092, h * .14)));
    const vector = (r, i) => [unit * r * cos(i * turn / 8), unit * r * sin(i * turn / 8)];
    const star = [], rim = [], petals = [], leaves = new Path2D();
    const outline = new Path2D();
    const corner = i => vector(1 / cos(turn / 16), i + .5);
    for (let i = 0; i < 8; i++) {
      const tip = vector(.63, i);
      const notch = vector(.482, i + .5);
      const point = vector(.9, i + .5);
      const next = vector(.63, i + 1);
      star.push(tip, notch);
      rim.push(corner(i));
      const petal = polygon([tip, point, next, notch]);
      const leaf = polygon([tip, vector(.9, i - .5), vector(1, i), point]);
      outline.addPath(petal);
      outline.addPath(leaf);
      petals.push(petal);
      leaves.addPath(leaf);
    }
    const heart = polygon(star);
    const octagon = polygon(rim);
    const inset = new Path2D();
    inset.addPath(heart, new DOMMatrix().scale(.72));
    const diamond = polygon([[1,.414],[1.586,1],[1,1.586],[.414,1]].map(([x,y]) => [x*unit, y*unit]));
    const center = new Path2D();
    center.addPath(heart, new DOMMatrix().scale(.32));
    const tiles = [];
    for (let j = -1; j <= Math.ceil(h / (unit * 2)); j++) {
      for (let i = -1; i <= Math.ceil(w / (unit * 2)); i++) {
        const x = unit * (.38 + 2 * i), y = unit * (.44 + 2 * j);
        if (x - unit >= w || y - unit >= h) continue;
        const u = x / w, v = y / h;
        const fade = small ? .87 : .18 + .82 * clamp((Math.abs(u - .5) * 1.7 + Math.abs(v - .5) - .34) * 1.7);
        const phase = i * 1.1 + j * 1.45;
        tiles.push({x, y, fade, phase, index: (i * 5 + j * 3 + 16) % 8});
      }
    }

    return t => {
      for (const {x, y, fade, phase, index} of tiles) {
        c.save();
        c.translate(x, y);
        const light = .5 + .5 * cos(phase - t * .65);
        const f = fade * (.44 + .56 * light);
        fill(c, diamond, index % 3 ? white : sky, f * .29);
        fill(c, octagon, white, fade * .4);
        fill(c, heart, sky, f * (.09 + .31 * light));
        fill(c, inset, white, fade * .66);
        fill(c, leaves, sky, f * .17);
        fill(c, center, index === 0 ? amber : sky, f * (index === 0 ? .84 : .16));
        line(c, center, white, f, 1.5);
        for (let k = 0; k < 8; k++) {
          const glow = .5 + .5 * cos(phase + k * turn / 8 - t * .85);
          const gold = (index + k) % 8 === 0 && index % 3 !== 0;
          fill(c, petals[k], gold ? amber : blue, f * (.08 + (gold ? .76 : .32) * glow));
        }
        line(c, outline, blue, fade * .23, small ? .6 : .85);
        line(c, octagon, blue, fade * .21, .85);
        line(c, heart, white, fade * .96, small ? 1.3 : 2.7);
        line(c, inset, index % 3 ? blue : amber, f * .58, 1);
        c.restore();
      }
    };
  }

  function folios(c, w, h, small) {
    const size = small ? 42 : Math.min(208, Math.max(106, Math.min(w * .147, h * .28)));
    const page = polygon([[0,0],[77,0],[100,23],[100,133],[0,133]]);
    const fold = polygon([[77,0],[100,23],[77,23]]);
    const tab = polygon([[52,-1],[65,-1],[65,31],[58.5,25],[52,31]]);
    const rules = new Path2D();
    for (let i = 0; i < 8; i++) rules.rect(13, 44 + i * 8, i === 3 ? 48 : i === 7 ? 30 : 74, 1.45);
    const heading = new Path2D();
    heading.rect(13, 19, 27, 4);
    heading.rect(13, 27, 18, 2);
    const paper = c.createLinearGradient(0, 0, 100, 133);
    paper.addColorStop(0, white);
    paper.addColorStop(1, '#d7edf9');
    const seal = new Path2D();
    seal.arc(50, 38, 14, 0, turn);
    const stamp = polygon([[50,28],[60,38],[50,48],[40,38]]);
    const piles = small
      ? Array.from({length: Math.ceil(w / 77) + 1}, (_, i) => [i*77 + 9, h*.52, .9, i*1.37, 3])
      : [
          [w*.07, h*.29, 1.03, .4, 5], [w*.91, h*.75, 1.12, 3.3, 5],
          [w*.16, h*.92, .71, 2.2, 3], [w*.81, h*.065, .68, 5.1, 3],
        ];

    const guides = new Path2D();
    if (!small) {
      for (const [x,y,scale] of piles) {
        const gap = size * scale * .67;
        for (const dir of [-1, 1]) {
          for (const shift of [-gap, gap]) {
            guides.moveTo(x - gap * 2.4, y + shift - dir * gap * 1.39);
            guides.lineTo(x + gap * 2.4, y + shift + dir * gap * 1.39);
          }
        }
      }
    }
    return t => {
      if (!small) {
        c.setLineDash([3, 5]);
        line(c, guides, blue, .26, .9);
        c.setLineDash([]);
      }
      for (const [x,y,scale,phase,count] of piles) {
        const unit = size * scale / 100;
        const spread = .5 + .5 * sin(t * .67 + phase);
        for (let i = 0; i < count; i++) {
          const top = i === count - 1;
          const height = (i - (count - 1) / 2) * (12 + spread * 10);
          c.save();
          c.translate(x + unit * (i * 3 * sin(t * .52 + phase)),
                      y + unit * (6 * cos(t * .59 + phase) - height));
          c.transform(.866*unit, .5*unit, -.866*unit, .5*unit, 0, 0);
          c.rotate((i - 1) * .035 * sin(t * .5 + phase));
          c.translate(-50, -66.5);
          fill(c, page, i === 0 ? sky : paper, top ? .94 : .66);
          line(c, page, blue, top ? .38 : .29, 1.2 / unit);
          fill(c, fold, sky, .53);
          if (top) {
            if (count === 5 || small) {
              fill(c, heading, blue, .58);
              fill(c, rules, blue, .25);
              fill(c, tab, amber, .92);
            } else {
              line(c, seal, amber, .9, 2);
              fill(c, stamp, amber, .62);
              c.save();
              c.translate(0, 29);
              c.scale(1, .85);
              fill(c, rules, blue, .31);
              c.restore();
            }
            line(c, fold, blue, .4, .7 / unit);
          }
          c.restore();
        }
      }
    };
  }

  function astrolabe(c, w, h, small) {
    const radius = small ? 63 : Math.min(w * .3, h * .57);
    const dials = small
      ? [[w*.17, h*1.02, 1, .1], [w*.79, -h*.12, 1.13, 3.2]]
      : [[w*.018, h*.79, 1.13, .4], [w*.96, h*.174, .86, 2.3]];
    const radial = (r, a) => [r * cos(a), r * sin(a)];
    function ring(r) {
      const p = new Path2D();
      p.arc(0, 0, r, 0, turn);
      return p;
    }
    function scale(n, outer, size) {
      const p = new Path2D();
      for (let i = 0; i < n; i++) {
        const a = turn * i / n;
        p.moveTo(...radial(outer, a));
        p.lineTo(...radial(outer - size * (i%5 ? .45 : 1), a));
      }
      return p;
    }
    const pivot = ring(.031), bezel = ring(1), track = ring(.88), inner = ring(.74), hub = ring(.32);
    const orbit = ring(1.18), rim = ring(.97), core = ring(.074);
    const skyMap = new Path2D();
    for (let i = 0; i < 6; i++) {
      const offset = radial(.31, i * turn / 6);
      skyMap.addPath(ring(.419), new DOMMatrix().translate(...offset));
    }
    const ticks = scale(small ? 60 : 240, .963, .075);
    const minutes = scale(small ? 40 : 120, .734, .036);
    const rays = new Path2D(), facets = new Path2D();
    for (let i = 0; i < 16; i++) {
      const a = turn * i / 16;
      const tip = radial(i%2 ? .38 : i%4 ? .51 : .67, a);
      const side = radial(.15, a - turn/32);
      rays.addPath(polygon([side,tip,radial(.15,a+turn/32)]));
      facets.addPath(polygon([[0,0],side,tip]));
    }
    const hand = polygon([[-.3,0],[0,-.017],[.86,0],[0,.017]]);
    const pointer = polygon([[.8,0],[.88,-.036],[.96,0],[.88,.036]]);
    const glint = polygon([[0,-1],[.17,-.2],[.75,0],[.17,.2],[0,1],[-.17,.2],[-.75,0],[-.17,-.2]]);
    const stars = Array.from({length: small ? 14 : 54}, (_, i) => ({
      x: (i * .618034 % 1) * w, y: (.5 + .49 * sin(i * 33.617)) * h,
      size: (small ? 2 : 4) + (i % 5) * (small ? .6 : 1.35), phase: i * 4.13,
    }));

    return t => {
      for (const [x, y, k, offset] of dials) {
        const r = radius * k, px = 1 / r;
        c.save();
        c.translate(x, y);
        c.scale(r, r);
        fill(c, bezel, sky, .12);
        fill(c, track, white, .55);
        fill(c, inner, sky, .105);
        line(c, orbit, sky, .46, px);
        line(c, bezel, blue, .48, px * 1.2);
        line(c, rim, blue, .42, px);
        line(c, track, blue, .36, px);
        line(c, inner, amber, .87, px * 1.3);
        line(c, hub, blue, .43, px);
        c.rotate(offset + t * .043);
        line(c, ticks, blue, .62, px * 1.15);
        if (!small) line(c, skyMap, blue, .3, .87 * px);
        fill(c, rays, white, .86);
        fill(c, facets, blue, .3);
        line(c, rays, blue, .45, px);
        c.rotate(-t * .104);
        line(c, minutes, blue, .63, px);
        c.rotate(offset - .29);
        fill(c, hand, blue, .63);
        fill(c, pointer, amber, .96);
        fill(c, core, white, 1);
        line(c, core, amber, 1, px * 1.8);
        fill(c, pivot, amber, .92);
        c.restore();
      }
      for (const star of stars) {
        const pulse = .5 + .5 * sin(t * .97 + star.phase);
        const r = star.size * (.58 + .42 * pulse);
        c.save();
        c.translate(star.x, star.y);
        c.scale(r, r);
        fill(c, glint, star.phase % 3 > 1 ? sky : amber, .37 + .6 * pulse);
        c.restore();
      }
    };
  }

  const designs = {...fieldStudies, ...detailStudies, ...quietStudies, tides, rosettes, folios, astrolabe};
  const get = selector => document.querySelector(selector);
  const all = selector => Array.from(document.querySelectorAll(selector));
  const collection = get('#collection');
  const intensity = get('#intensity');
  let choices;
  const motion = matchMedia('(prefers-reduced-motion: reduce)');
  const scenes = all('canvas').map(canvas => ({
    canvas, context: canvas.getContext('2d'), small: canvas.closest('.header') !== null,
    visible: false, paint: null, next: 0,
  }));
  let design, playing = !motion.matches;
  let frame, timer, previous, time = 0;

  function prepare(scene) {
    const {canvas, context, small} = scene;
    const {width, height} = canvas.getBoundingClientRect();
    scene.paint = null;
    if (!width || !height || !context) return;
    const quiet = design in quietStudies;
    const detail = design in detailStudies || design in fieldStudies;
    let pixels = small ? 300000 : 2200000;
    if (quiet) pixels = small ? 72000 : 360000;
    if (detail) pixels = small ? 180000 : 1750000;
    const dpr = Math.min(devicePixelRatio || 1, quiet ? 1 : 2, Math.sqrt(pixels / (width * height)));
    canvas.width = Math.floor(width * dpr);
    canvas.height = Math.floor(height * dpr);
    context.setTransform(canvas.width / width, 0, 0, canvas.height / height, 0, 0);
    const draw = designs[design](context, width, height, small);
    const rate = detail ? 18 : (quiet || design === 'rosettes' ? 12 : 24);
    scene.interval = 1000 / (small ? rate / 2 : rate);
    scene.paint = () => {
      context.clearRect(0, 0, width, height);
      context.save();
      draw(time);
      context.restore();
    };
    scene.next = 0;
  }

  // Use one clock. Do not draw if the tab or both previews are hidden.
  function tick(now) {
    if (previous != null) time += Math.min(100, now - previous) / 1000;
    previous = now;
    let next = Infinity;
    for (const scene of scenes) {
      if (!scene.visible || !scene.paint) continue;
      if (now >= scene.next - 1) {
        scene.paint();
        const interval = scene.interval;
        scene.next = (now - scene.next < interval ? scene.next : now) + interval;
      }
      next = Math.min(next, scene.next);
    }
    if (playing && Number.isFinite(next)) {
      timer = setTimeout(() => { frame = requestAnimationFrame(tick); }, Math.max(0, next - performance.now() - 7));
    }
  }

  function sync() {
    clearTimeout(timer);
    cancelAnimationFrame(frame);
    previous = null;
    if (!document.hidden && intensity.valueAsNumber > 0) tick(performance.now());
  }

  function select(name) {
    if (design === name) return;
    design = name;
    for (const button of choices) button.setAttribute('aria-pressed', button.dataset.art === design);
    for (const scene of scenes) prepare(scene);
    sync();
  }

  function playback(on) {
    playing = on;
    const label = on ? 'Pause' : 'Play';
    get('#play').title = label + ' (Space)';
    get('#play').setAttribute('aria-label', label);
    get('#play span').textContent = label;
    get('#play path').setAttribute('d', on ? 'M4 3h4v14H4zm8 0h4v14h-4z' : 'M4 2l13 8-13 8z');
    sync();
  }

  function toggleInterface() {
    const clean = get('.gallery').classList.toggle('clean');
    const label = clean ? 'Show the interface' : 'Hide the interface';
    get('#interface').title = label + ' (H)';
    get('#interface').setAttribute('aria-label', label);
    get('.slash').style.display = clean ? '' : 'none';
  }

  function expand(full) {
    get('.gallery').classList.toggle('expanded', full);
    get(full ? '#restore' : '#expand').focus({preventScroll: true});
  }

  get('#language').onclick = () => {
    const arabic = get('#language').lang === 'ar';
    for (const element of all('[data-ar]')) {
      element.dataset.en ??= element.textContent;
      element.textContent = arabic ? element.dataset.ar : element.dataset.en;
    }
    for (const element of all('.scene')) {
      element.lang = arabic ? 'ar' : 'en';
      element.dir = arabic ? 'rtl' : 'ltr';
    }
    get('#language').lang = arabic ? 'en' : 'ar';
    get('#language').textContent = arabic ? 'English' : 'العربية';
    get('#language').title = arabic ? 'Preview in English' : 'Preview in Arabic';
  };
  get('#expand').onclick = () => expand(true);
  get('#restore').onclick = () => expand(false);
  get('#interface').onclick = toggleInterface;
  get('#play').onclick = () => playback(!playing);
  for (const button of all('[data-art]')) button.onclick = () => select(button.dataset.art);

  function setIntensity() {
    get('.gallery').style.setProperty('--intensity', intensity.valueAsNumber / 100);
    get('.strength output').value = intensity.value + '%';
    sync();
  }

  function switchCollection() {
    for (const nav of all('.choices')) nav.hidden = nav.id !== collection.value;
    choices = all('.choices:not([hidden]) [data-art]');
    const initial = choices.find(button => button.hasAttribute('data-default')) ?? choices[0];
    select(initial.dataset.art);
  }
  collection.onchange = switchCollection;
  intensity.oninput = setIntensity;

  document.addEventListener('keydown', event => {
    if (event.altKey || event.ctrlKey || event.metaKey || event.repeat) return;
    const key = event.key.toLowerCase();
    const expanded = get('.gallery').classList.contains('expanded');
    if (/^[1-9]$/.test(key) && Number(key) <= choices.length) select(choices[Number(key) - 1].dataset.art);
    if (key === 'h') toggleInterface();
    if (key === 'f') expand(!expanded);
    if (key === 'escape' && expanded) expand(false);
    if (key === ' ' && !event.target.matches('button, select, input')) {
      event.preventDefault();
      playback(!playing);
    }
  });

  const sizes = new ResizeObserver(entries => {
    for (const entry of entries) prepare(scenes.find(scene => scene.canvas === entry.target));
    sync();
  });
  const visibility = new IntersectionObserver(entries => {
    for (const entry of entries) {
      const scene = scenes.find(item => item.canvas === entry.target);
      scene.visible = entry.isIntersecting;
      scene.next = 0;
    }
    sync();
  });
  document.addEventListener('visibilitychange', sync);
  motion.addEventListener('change', () => playback(!motion.matches));
  switchCollection();
  setIntensity();
  playback(playing);
  for (const scene of scenes) {
    sizes.observe(scene.canvas);
    visibility.observe(scene.canvas);
  }
})();
