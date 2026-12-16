// Use the same blue and amber inks for the large and small previews.
const fieldStudies = (() => {
  'use strict';

  const {PI, sin, cos, min, max, sqrt} = Math;
  const blue = '#268bd2', amber = '#f1b642';
  const turn = 2 * PI;

  function stroke(c, path, color, width, alpha) {
    c.globalAlpha = alpha;
    c.strokeStyle = color;
    c.lineWidth = width;
    c.stroke(path);
  }

  function dot(c, x, y, radius, warm, alpha) {
    c.globalAlpha = alpha;
    c.fillStyle = warm ? amber : blue;
    c.beginPath();
    c.arc(x, y, radius, 0, turn);
    c.fill();
  }

  function groupMarks(samples) {
    const groups = Array.from({length: 14}, () => []);
    for (const p of samples) {
      const level = min(6, Math.floor(7 * p.weight));
      if (level > 0) groups[level + (p.warm ? 7 : 0)].push(p);
    }
    return groups;
  }

  // Draw marks of similar weight in one operation. Each mark keeps its ink as it moves.
  function marks(c, samples, draw, width) {
    const groups = groupMarks(samples);
    return t => {
      c.lineCap = 'round';
      groups.forEach((group, index) => {
        if (!group.length) return;
        const path = new Path2D();
        for (const p of group) draw(path, p, t);
        const level = index % 7;
        if (index >= 7) stroke(c, path, amber, width * 1.13, level * .123);
        else stroke(c, path, blue, width, level * .068);
      });
    };
  }

  // A ripple changes the length and direction of each small stroke in place.
  function ripple(c, w, h, small) {
    const step = small ? max(8, w / 200) : max(12, sqrt(w * h / 4700));
    const reach = small ? w * .28 : min(w * .38, h * .76);
    const samples = [];
    for (let side = 0; side < 2; side++) {
      const cy = h * (side ? .28 : .68);
      for (let j = 0; j * step < h; j++) {
        const y = (j + .5) * step;
        for (let i = 0; i * step < reach; i++) {
          const x = step * (i + (j % 2 ? .25 : .75));
          const dx = x - reach * (small ? .58 : .16);
          const dy = y - cy;
          const radius = Math.hypot(dx, dy);
          const edge = min(1, x / reach);
          const weight = small ? sin(PI * edge) : (.5 + .5 * cos(PI * edge)) * (.9 + .1 * cos(5 * dy / h));
          samples.push({
            x: side ? w - x : x, y, weight,
            angle: Math.atan2(dy, side ? -dx : dx) + PI / 2,
            phase: radius / step * .36 + side * 2.4,
            warm: cos(radius / step * .47 - 1.2 + side * .4) > .77,
          });
        }
      }
    }
    const span = min(4.5, step * .31);
    return marks(c, samples, (path, p, time) => {
      const a = p.phase - time * (small ? .21 : .32);
      const direction = p.angle + .55 * sin(a);
      const crest = .5 + .5 * cos(a);
      const length = span * (.08 + crest * crest * p.weight);
      const x = length * cos(direction), y = length * sin(direction);
      path.moveTo(p.x - x, p.y - y);
      path.lineTo(p.x + x, p.y + y);
    }, small ? 1.22 : 1.53);
  }

  // A loose mesh of dots moves like a light fabric. Keep its edges open.
  function veil(c, w, h, small) {
    const span = small ? w * .29 : min(w * .34, h * .72);
    const gap = small ? max(8, w / 190) : max(12, sqrt(span * h / 1550));
    const samples = [];
    for (let side = 0; side < 2; side++) {
      for (let i = 0; i * gap < span; i++) {
        const u = (i + .5) * gap / span;
        const weight = sin(PI * min(1, u));
        for (let j = -3; j * gap < h + 3 * gap; j++) {
          const y = j * gap;
          const v = y / h;
          const a = v * (small ? 1.1 : 5.9) - u * 2.8 + side * 2;
          const x = u * span + span * (small ? .035 : .14) * sin(a) - span * .1;
          samples.push({
            x: side ? w - x : x, y: y + gap * (small ? .73 : 1.9) * sin(a + u * 7),
            angle: a, depth: u * turn - v * (small ? .8 : 3.1), weight,
            warm: (i + 2 * side) % 8 < 2,
          });
        }
      }
    }
    return marks(c, samples, (path, p, time) => {
      const t = time * (small ? .095 : .155);
      const x = p.x + gap * (small ? .6 : 1.2) * cos(t + p.angle);
      const y = p.y + gap * (small ? .43 : .86) * sin(t + p.depth);
      const d = (.5 + .5 * cos(p.angle - t * 1.23)) * p.weight;
      path.moveTo(x, y);
      path.lineTo(x + .09 + d * .95, y + d * .39);
    }, small ? 1.8 : 2.08);
  }

  // A pair turns about a common centre. Its thread fades as the points separate.
  function duet(c, w, h, small) {
    const layout = small ? [
      [.123,.52,.78], [.19,.44,.94], [.78,.59,.85], [.84,.45,.78],
    ] : [
      [.035,.21,.66], [.154,.12,1.05], [.289,.055,.61], [.107,.425,1.22],
      [.221,.56,.66], [.039,.71,1.03], [.176,.844,1.12], [.36,.947,.81],
      [.56,.074,.59], [.756,.103,.97], [.949,.168,.68], [.853,.34,.96],
      [.965,.55,1.08], [.83,.72,.79], [.915,.896,1.17], [.672,.946,.71],
    ];
    const size = small ? min(37, w * .024) : min(w * .047, h * .086);
    const pairs = layout.map(([x,y,scale], i) => ({
      x: w * x, y: h * y, radius: size * scale,
      phase: 2.39996 * i, angle: small ? .18 * cos(i * 3) : 1.14 * sin(i * 2.3 - .5),
      warm: i % 2 === 1,
    }));
    return time => {
      for (const p of pairs) {
        const t = p.phase + time * (small ? .12 : .19);
        const angle = p.angle + (small ? .21 : .32) * sin(t);
        const d = p.radius * (.79 + .21 * cos(t * .87));
        const lift = d * (.28 + .47 * sin(t * .72));
        const size = small ? .72 : 1;
        c.save();
        c.translate(p.x + p.radius * .13 * sin(t * .85), p.y + p.radius * .12 * cos(t));
        c.rotate(angle);
        const curve = new Path2D();
        curve.moveTo(-d, 0);
        curve.quadraticCurveTo(0, lift, d, 0);
        const ink = c.createLinearGradient(-d, 0, d, 0);
        ink.addColorStop(0, blue);
        ink.addColorStop(p.warm ? .52 : .38, amber);
        ink.addColorStop(1, p.warm ? amber : blue);
        stroke(c, curve, ink, 1.12, .46 - .12 * cos(t * .87));
        dot(c, -d, 0, 2.35 * size, false, .62);
        dot(c, d, 0, (p.warm ? 3.25 : 1.85) * size, p.warm, p.warm ? 1 : .52);
        const u = .5 + .36 * sin(t * 1.15);
        const x = (2 * u - 1) * d, y = 2 * u * (1 - u) * lift;
        dot(c, x, y, 4.6 * size, true, .19);
        dot(c, x, y, 2.2 * size, true, .98);
        c.restore();
      }
    };
  }

  // The marks turn with each nearby arc. Prepare their offsets once for each size.
  function flux(c, w, h, small) {
    const layout = small ? [[.17,.52,1,0], [.817,.475,1,.1]] : [
      [.095,.185,1.02,-.36], [.148,.69,1.18,.69], [.355,.952,.68,-.15],
      [.71,.051,.64,.19], [.88,.309,1.17,-.68], [.91,.832,.92,.28],
    ];
    const scale = small ? min(w * .054, h * 1.25) : min(w * .08, h * .16);
    const groups = layout.map(([x,y,length,angle], i) => {
      const radius = scale * length;
      const columns = min(8, max(3, Math.round(radius / (small ? 8 : 12))));
      const rows = Math.round(columns * .75);
      const gap = radius / columns;
      const samples = [];
      for (let j = -rows; j <= rows; j++) {
        for (let k = -Math.ceil(columns * 1.4); k <= columns * 1.4; k++) {
          const u = k / columns, v = j / rows;
          const weight = max(0, 1 - .46 * u * u - v * v);
          if (weight < .15 || !j) continue;
          const warm = j === (i % 2 ? -1 : 1) || (Math.abs(j) === 2 && Math.abs(u) < .5);
          samples.push({u, v, weight, x: k * gap, y: j * gap, warm});
        }
      }
      const field = marks(c, samples, (path, p, bend) => {
        const theta = Math.atan(-bend * p.u + p.u * p.v * .86);
        const length = gap * .26 * p.weight;
        const dx = length * cos(theta), dy = length * sin(theta);
        const y = p.y + bend * radius * .5 * (1 - p.u * p.u);
        path.moveTo(p.x - dx, y - dy);
        path.lineTo(p.x + dx, y + dy);
      }, small ? 1.1 : 1.28);
      return {x: x * w, y: y * h, radius, angle, phase: i * 2.47, field};
    });
    return time => {
      for (const g of groups) {
        const t = time * (small ? .12 : .18) + g.phase;
        const bend = .44 * sin(t);
        const r = g.radius;
        c.save();
        c.translate(g.x, g.y + .08 * r * cos(t));
        c.rotate(g.angle + .118 * cos(t * .8));
        g.field(bend);
        const line = new Path2D();
        line.moveTo(-r, 0);
        line.quadraticCurveTo(0, r * bend, r, 0);
        stroke(c, line, amber, 1.05, .61);
        dot(c, -r, 0, small ? 1.8 : 2.5, false, .72);
        dot(c, r, 0, small ? 1.6 : 2.2, false, .52);
        const u = .67 * sin(t * .83);
        dot(c, r * u, r * bend * .5 * (1 - u * u), small ? 2.4 : 3.25, true, 1);
        c.restore();
      }
    };
  }

  // Use the top and bottom edges when the card takes most of the screen width.
  function edges(pattern, speed = 1) {
    return (c, width, height, small) => {
      const portrait = !small && width < 920;
      const w = portrait ? height : width, h = portrait ? width : height;
      const span = small ? min(w * .22, h * 5) : min(w * .33, h * .72);
      const gap = small ? max(7, sqrt(span * h / 300)) : max(11, sqrt(span * h / 1800));
      const paint = pattern(c, span, h, gap, small);
      const rate = speed * (small ? .075 : .115);
      return time => {
        if (portrait) {
          c.translate(width, 0);
          c.rotate(PI / 2);
        }
        for (let side = 0; side < 2; side++) {
          c.save();
          if (side) {
            c.translate(w, h);
            c.rotate(PI);
          }
          if (small) c.translate(w * .17 - span * .5, 0);
          paint(time * rate + side * 2.3);
          c.restore();
        }
      };
    };
  }

  const focusSpeed = 3;

  // Adjacent marks change depth together. Use less depth in the header.
  function softnessAt(p, t, small) {
    const depth = .5 + .34 * sin(1.96 * t + p.ridge) + .16 * cos(1.28 * t - p.fold);
    const blur = depth * depth * (3 - 2 * depth);
    return small ? .18 + .6 * blur : blur;
  }

  // Draw the soft edges of each group with wider strokes. Keep the ends round.
  function focusedStrokes(c, samples, draw, width, small) {
    const groups = groupMarks(samples);
    const steps = 24;
    return t => {
      c.lineCap = 'round';
      groups.forEach((group, index) => {
        if (!group.length) return;
        const paths = [];
        const color = index >= 7 ? amber : blue;
        const alpha = (index % 7) * (index >= 7 ? .123 : .068);
        const size = width * (index >= 7 ? 1.13 : 1);
        for (const p of group) {
          const blur = softnessAt(p, t, small);
          const level = Math.round(blur * (steps - 1));
          const path = paths[level] ??= new Path2D();
          draw(path, p, t, 1.08 - .16 * blur);
        }
        paths.forEach((path, i) => {
          const blur = i / (steps - 1);
          const opacity = alpha / (1 + 3.2 * blur * blur);
          const core = size * (1.17 - .32 * blur);
          const spread = size * blur * (1.1 + 1.8 * blur);
          stroke(c, path, color, core + spread, opacity * .16);
          stroke(c, path, color, core + .53 * spread, opacity * .38);
          stroke(c, path, color, core, opacity * .58);
        });
      });
    };
  }

  // Change the distance between adjacent contours by a fraction of one interval.
  const echo = edges((c, span, h, gap, small) => {
    const samples = [];
    const cx = span * (small ? .5 : .14), cy = h * (small ? .56 : .64);
    const radius = span * (small ? .53 : 1.08);
    const rings = max(5, Math.round(radius / gap));
    for (let i = 1; i <= rings; i++) {
      const u = i / rings, r = u * radius;
      const count = Math.ceil(turn * r / gap);
      for (let j = 0; j < count; j++) {
        const a = turn * (j + .36 * i) / count;
        const bend = 2 * a + u * 3;
        const dx = .76 * cos(a) - .42 * sin(a) + .09 * sin(bend);
        const dy = .31 * cos(a) + 1.16 * sin(a) - .11 * cos(bend);
        const x = cx + r * dx, y = cy + r * dy;
        if (x < -gap || y < -gap || y > h + gap) continue;
        samples.push({
          x, y, dx, dy, phase: 9 * u - a * 2,
          ridge: u * (11 + 2.4 * sin(a + 3 * u)), fold: u * (6 + 3.7 * cos(a)),
          tx: -.76 * sin(a) - .42 * cos(a) + .18 * cos(bend),
          ty: 1.16 * cos(a) - .31 * sin(a) + .22 * sin(bend),
          weight: (1 - u * u) * (.8 + .2 * cos(a * 3 - 4 * u)),
          warm: i % (small ? 7 : 9) === 4,
        });
      }
    }
    return focusedStrokes(c, samples, (path, p, t, scale) => {
      const shift = gap * .34 * sin(p.phase - t);
      const x = p.x + shift * p.dx, y = p.y + shift * p.dy;
      const length = scale * min(gap, 18) * (.16 + .137 * cos(p.phase + t * 1.4));
      const dx = length * p.tx, dy = length * p.ty;
      path.moveTo(x - dx, y - dy);
      path.lineTo(x + dx, y + dy);
    }, small ? 1.28 : 1.55, small);
  }, focusSpeed);

  // Prepare the soft edges once. Each frame needs only one small image per dot.
  function focusDots() {
    const tile = 20, steps = 48;
    const dots = document.createElement('canvas');
    dots.width = tile * steps;
    dots.height = tile * 2;
    const ink = dots.getContext('2d');
    for (let i = 0; i < steps; i++) {
      const blur = i / (steps - 1);
      const x = (i + .5) * tile;
      const core = max(0, 1.12 - 1.5 * blur) * tile / 8;
      const edge = (1.74 + 1.9 * blur * blur) * tile / 8;
      ink.globalAlpha = 1 / (1 + 3.2 * blur * blur);
      for (const [row, color] of [blue, amber].entries()) {
        const y = (row + .5) * tile;
        const dot = ink.createRadialGradient(x, y, core, x, y, edge);
        dot.addColorStop(0, color);
        dot.addColorStop(.2, color + 'e6');
        dot.addColorStop(.5, color + '70');
        dot.addColorStop(.8, color + '13');
        dot.addColorStop(1, color + '00');
        ink.fillStyle = dot;
        ink.fillRect(i * tile, row * tile, tile, tile);
      }
    }
    return {dots, tile, steps};
  }

  function dotField(c, bands, gap, small) {
    const {dots, tile, steps} = focusDots();
    return t => {
      c.imageSmoothingQuality = 'medium';
      for (const band of bands) {
        c.globalAlpha = band.opacity;
        for (const p of band.points) {
          const softness = softnessAt(p, t, small);
          const frame = Math.round(softness * (steps - 1));
          const x = p.x + gap * .71 * sin(t + p.phase);
          const y = p.y + gap * .48 * sin(p.phase - t);
          const size = band.size * (1.08 - .16 * softness);
          c.drawImage(dots, frame * tile, band.warm ? tile : 0, tile, tile,
            x - size / 2, y - size / 2, size, size);
        }
      }
    };
  }

  // Let the dot columns narrow and open as the fold moves.
  const silk = edges((c, span, h, gap, small) => {
    const bands = [];
    const columns = Math.ceil(span / gap);
    const height = small ? .65 * gap : min(2.6 * gap, .046 * h);
    const bend = small ? 2.1 : 7.3;
    for (let i = 0; i <= columns; i++) {
      const u = i * 2 / columns - 1;
      const warm = i % 9 === 4;
      const size = (small ? 6.3 : 8) * (warm ? 1.13 : 1);
      const opacity = (1 - u * u) * (warm ? .74 : .41);
      if (opacity < .04) continue;
      const points = [];
      for (let j = -4; j * gap < h + 4 * gap; j++) {
        const y = j * gap + height * sin(j * gap / h * bend * .71 + u * 2.1 - .67);
        const a = y / h * bend + (small ? .22 : -.94);
        const center = small ? .5 + .06 * sin(a) : .3 + .21 * sin(a);
        const width = small ? .44 - .08 * sin(a) : .39 - .17 * sin(a + .75);
        const x = span * (center + width * u);
        if (x < -gap * 1.3 || y < -gap || y > h + gap) continue;
        points.push({
          x, y, phase: a - u * 1.85,
          ridge: 1.55 * a + u * 3.4 + .75 * sin(3 * u - .63 * a),
          fold: .75 * a - 4.8 * u,
        });
      }
      bands.push({points, size, opacity, warm});
    }
    return dotField(c, bands, gap, small);
  }, focusSpeed);

  // Use the golden angle to keep equal space between the marks of the spiral.
  const bloom = edges((c, span, h, gap, small) => {
    const samples = [];
    const radius = span * (small ? .52 : .87);
    const cx = span * (small ? .5 : .215), cy = h * (small ? .51 : .61);
    const count = Math.ceil(PI * radius * radius / (gap * gap));
    for (let i = 0; i < count; i++) {
      const a = i * PI * (3 - sqrt(5));
      const u = sqrt((i + .5) / count);
      const dx = cos(a), dy = sin(a);
      const x = cx + u * radius * dx, y = cy + u * radius * dy;
      if (x < -gap || y < -gap || y > h + gap) continue;
      samples.push({
        x, y, dx, dy, phase: 8 * u - a * 3,
        ridge: u * (8 + 4.4 * cos(3 * a - 5 * u)), fold: u * (5 + 4 * sin(a + 4 * u)),
        weight: (1 - u * u) * (.86 + .14 * cos(a * 5 + 6 * u)),
        warm: i % (small ? 21 : 55) % 9 === 0,
      });
    }
    return focusedStrokes(c, samples, (path, p, t, scale) => {
      const a = t + p.phase;
      const offset = gap * .28 * cos(a);
      const x = p.x + p.dx * offset, y = p.y + p.dy * offset;
      const tilt = .93 + .26 * sin(a);
      const length = scale * min(gap, 18) * (.14 + .118 * sin(t * 1.3 - p.phase));
      const dx = length * (p.dx * cos(tilt) - p.dy * sin(tilt));
      const dy = length * (p.dy * cos(tilt) + p.dx * sin(tilt));
      path.moveTo(x - dx, y - dy);
      path.lineTo(x + dx, y + dy);
    }, small ? 1.42 : 1.85, small);
  }, focusSpeed);

  // Set the rows closer together on the far side of the crest.
  const dune = edges((c, span, h, gap, small) => {
    const samples = [];
    const reach = small ? span : span * 1.36;
    const rows = Math.ceil(h * (small ? 1.6 : .63) / gap);
    const columns = Math.ceil(reach / gap);
    for (let j = 0; j <= rows; j++) {
      const v = j / rows;
      for (let i = -Math.ceil(.1 * columns); i <= columns; i++) {
        const u = i / columns + .135 * (v - .5);
        if (u > 1 || u * reach < -gap) continue;
        const a = u * 6.7 + .5;
        const crest = small ? -.15 - .26 * sin(a) : .45 - .195 * sin(a) + .055 * cos(11 * u + 1);
        const depth = small ? 1.31 : .25 - .12 * cos(5 * u - 1) + .43 * v;
        samples.push({
          x: reach * u, y: h * (crest + v * depth),
          phase: a - v * 2.4,
          weight: sin(PI * v) * (small ? sin(PI * u) : 1 - u * u),
          warm: j % 9 === 5,
        });
      }
    }
    return marks(c, samples, (path, p, t) => {
      const x = p.x + gap * .24 * sin(p.phase + t);
      const y = p.y + gap * .84 * cos(p.phase - t);
      path.moveTo(x, y);
      path.lineTo(x + .45 + .37 * cos(p.phase + t), y);
    }, small ? 1.65 : 2.15);
  });

  // Put the two crests at different depths. Space the rows farther apart in front.
  const crest = edges((c, span, h, gap, small) => {
    const samples = [];
    const reach = span * (small ? 1 : 1.25);
    const rows = Math.ceil(h * (small ? .94 : .37) / gap);
    const columns = Math.ceil(reach / gap);
    for (let layer = 0; layer < 2; layer++) {
      for (let j = 0; j < rows; j++) {
        const v = j / rows;
        for (let i = -2; i <= columns + 2; i++) {
          const u = (i + .5 * layer + 1.8 * sin(2.5 * v + layer)) / columns;
          if (u * reach < -gap || u > 1) continue;
          const a = u * 5.8 + (layer ? 1.76 : -.48);
          const peak = small ? -.09 + .42 * layer - .19 * sin(a)
            : .24 + .3 * layer - .13 * sin(a) - .048 * sin(1.7 * a);
          const slope = small ? .8 : .38 + .08 * cos(a);
          const weight = sin(PI * v) ** .65 * (small ? sin(PI * u) : 1 - u * u);
          samples.push({
            x: u * reach, y: h * (peak + slope * v * (.58 + .7 * v)),
            phase: a + v * 1.9, ridge: 1.5 * a - 4 * v, fold: 2.8 * v + a,
            weight: weight * (layer ? 1 : .91), warm: (j + 3 * layer) % 9 === 5,
          });
        }
      }
    }
    const bands = groupMarks(samples).map((points, i) => ({
      points, warm: i >= 7, size: (small ? 6.3 : 8) * (i >= 7 ? 1.13 : 1),
      opacity: (i % 7) * (i >= 7 ? .123 : .068),
    }));
    return dotField(c, bands, gap, small);
  }, focusSpeed);

  // Project a falling sheet of grains. Keep gravity vertical on both sides.
  function sand(c, w, h, small) {
    const {dots, tile, steps} = focusDots();
    const span = small ? min(w * .22, h * 5) : min(w * (w < 920 ? .44 : .29), h * .64);
    const count = small ? min(300, Math.ceil(span * h / 54))
      : min(1900, Math.ceil(span * h / 142));
    let seed = 481;
    function random() {
      seed = (Math.imul(1664525, seed) + 1013904223) >>> 0;
      return seed / 4294967296;
    }
    const grains = [];
    for (let side = 0; side < 2; side++) {
      for (let i = 0; i < count; i++) {
        // Two narrow streams cross in front of a wider curtain.
        const stream = i % 5 < 2 ? 1 : i % 5 === 2 ? -1 : 0;
        const u = stream ? (random() + random() - 1) * .29 : random() * 2 - 1;
        const warm = (stream === -1 && Math.abs(u) < .09) || random() < .05;
        grains.push({
          side, stream, u, warm, start: random(), speed: .86 + .28 * random(),
          thickness: (random() + random() - 1) * (stream ? .14 : .45),
          size: (small ? 4.6 : 6) * (.72 + .61 * random()),
          opacity: (warm ? .72 : .42) * (1 - .91 * u * u),
        });
      }
    }
    const speed = small ? .105 : min(.047, 29 / h);
    return time => {
      c.imageSmoothingQuality = 'medium';
      const t = time * focusSpeed * (small ? .075 : .115);
      for (const p of grains) {
        const age = (p.start + time * speed * p.speed) % 1;
        const v = age * (.62 + .38 * age);
        const phase = t + p.side * 2.3;
        const bend = v * (small ? 1.8 : 6.2) + p.side * .94 + .15 * sin(phase);
        const angle = bend * .84 - .7 + .14 * cos(phase);
        const z = (.68 * p.stream + p.u) * sin(angle) + p.thickness;
        const scale = 1 / (1 - .32 * z);
        const center = small ? .5 + .092 * sin(bend) : .39 + .135 * sin(bend - 1.01);
        const cross = .45 * p.stream * cos(angle) + p.u * (.84 + .3 * cos(angle))
          - p.thickness * sin(angle);
        const x = span * (center + .42 * cross * scale) + (small ? .17 * w - .5 * span : 0);
        const y = h * (v + .14 * v * (1 - v) * z);
        if (x < -6) continue;
        const blur = min(1, Math.abs(z - .3 - .23 * sin(.8 * phase)));
        const frame = Math.round((steps - 1) * blur);
        const size = p.size * scale * (p.stream ? 1.06 : 1);
        c.globalAlpha = p.opacity * min(1, age * 22, (1 - age) * 11);
        c.drawImage(dots, frame * tile, p.warm ? tile : 0, tile, tile,
          (p.side ? w - x : x) - size / 2, y - size / 2, size, size);
      }
    };
  }

  return {ripple, veil, duet, flux, echo, silk, bloom, dune, crest, sand};
})();
