// Canvas studies for the sign-in page and the application header.
const detailStudies = (() => {
  'use strict';

  const {PI, cos, sin, min, max} = Math;
  const turn = 2 * PI;
  const blue = '#268bd2', sky = '#69b4df', amber = '#f1b642', white = '#ffffff';
  const clamp = n => max(0, min(n, 1));

  function ink(c, path, color, alpha, pen) {
    c.strokeStyle = color;
    c.globalAlpha = alpha;
    c.lineWidth = pen;
    c.stroke(path);
  }

  // The two sets of engraved loops have different pitches. Rotate the plates slowly.
  function intaglio(c, w, h, small) {
    const r = small ? min(126, w * .105) : min(w * .31, h * .58);
    const count = small ? 37 : 101;
    function plate(n, offset, tangent, radial, slope) {
      const path = new Path2D();
      for (let i = 0; i < n; i++) {
        const a = i * turn / n;
        const bend = .06 * sin(6 * a);
        const x = offset * cos(a), y = offset * sin(a);
        const angle = a + slope + bend;
        path.moveTo(x + radial * cos(angle), y + radial * sin(angle));
        path.ellipse(x, y, radial, tangent, angle, 0, turn);
      }
      return path;
    }
    const lace = plate(count, .755, .34, .146, .58);
    const under = plate(count - 8, .74, .37, .124, -.43);
    const trim = plate(count, .469, .088, .021, .2);
    const hairline = new Path2D();
    const gold = new Path2D();
    for (const radius of [.424, .516, 1.057]) {
      hairline.moveTo(radius, 0);
      hairline.arc(0, 0, radius, 0, turn);
    }
    for (let i = 0; i < 7; i++) {
      const a = i * turn / 7;
      gold.moveTo(.537 * cos(a), .537 * sin(a));
      gold.arc(0, 0, .537, a, a + .44);
    }

    function print(x, y, scale, t, strength) {
      const size = r * scale;
      const px = 1 / size;
      c.save();
      c.translate(x, y);
      c.scale(size, size);
      const tone = c.createRadialGradient(0, 0, .43, 0, 0, 1.06);
      tone.addColorStop(0, sky + '00');
      tone.addColorStop(.52, sky + '25');
      tone.addColorStop(1, sky + '00');
      c.fillStyle = tone;
      c.globalAlpha = strength;
      c.fillRect(-1.1, -1.1, 2.2, 2.2);
      c.rotate(t * .015);
      ink(c, hairline, blue, .37 * strength, .95 * px);
      ink(c, trim, blue, .55 * strength, .86 * px);
      ink(c, lace, blue, .52 * strength, .8 * px);
      c.rotate(-t * .024);
      ink(c, under, blue, .27 * strength, .8 * px);
      ink(c, gold, amber, .95 * strength, 1.85 * px);
      c.restore();
    }

    return t => {
      if (small) {
        print(w * .155, h + r * .47, 1.03, t * .7, .9);
        print(w * .806, -r * .5, 1.15, 8 - t * .63, .9);
      } else {
        print(-r * .216, h * .875, 1.11, t, .9);
        print(w + r * .034, h * .047, .81, 17 - t * .88, .76);
      }
    };
  }

  // Each rib bends the same band of light. Change the light angle, not the glass.
  function glass(c, w, h, small) {
    const span = small ? w * .29 : min(w * .365, h * .91);
    const count = small ? 30 : 27;
    const pitch = span / count;
    const rib = c.createLinearGradient(0, 0, 1, 0);
    rib.addColorStop(0, '#268bd24d');
    rib.addColorStop(.04, '#fffffffa');
    rib.addColorStop(.13, '#ffffff70');
    rib.addColorStop(.39, '#ffffff02');
    rib.addColorStop(.78, '#69b4df16');
    rib.addColorStop(.97, '#268bd22d');
    rib.addColorStop(1, '#268bd25e');
    const light = c.createLinearGradient(.05, 0, .18, .985);
    light.addColorStop(0, sky + '00');
    light.addColorStop(.21, sky + '24');
    light.addColorStop(.38, blue + '78');
    light.addColorStop(.46, sky + '88');
    light.addColorStop(.54, white + 'ef');
    light.addColorStop(.57, amber + '48');
    light.addColorStop(.65, white + '95');
    light.addColorStop(.8, sky + '33');
    light.addColorStop(1, sky + '00');

    function illuminate(t, strength) {
      const peak = .58 + .14 * sin(.32 * t);
      const band = h * (small ? 1.67 : .83 + .12 * cos(.33 * t));
      for (let i = 0; i < count; i++) {
        const u = (i + .5) / count;
        const y = h * (peak + .26 * cos(u * 4.8 + .26 * t) - .2 * u);
        const taper = small ? sin(u * PI) : .5 + .5 * cos(u * PI);
        c.save();
        c.translate(i * pitch, 0);
        c.scale(pitch, 1);
        c.fillStyle = rib;
        c.globalAlpha = taper * strength * .61;
        c.fillRect(0, 0, 1, h);
        c.translate(0, y - band * .45);
        c.scale(1, band);
        c.fillStyle = light;
        c.globalAlpha = taper * strength;
        c.fillRect(0, -.23, 1, 1.33);
        c.restore();
      }
    }

    return t => {
      const clock = small ? t * .54 : t;
      illuminate(clock, .88);
      c.translate(w, h);
      c.rotate(PI);
      illuminate(clock * .82 + 7, .79);
    };
  }

  // Give each mark a fixed position. A travelling bend turns neighbouring marks in sequence.
  function current(c, w, h, small) {
    const step = small ? 9 : max(12, Math.sqrt(w * h / 5300));
    const reach = small ? .27 * w : min(w * .377, h * .82);
    const rows = Math.ceil(h / step);
    const marks = [];
    for (let side = 0; side < 2; side++) {
      for (let j = 0; j < rows; j++) {
        const y = (j + .5) * h / rows;
        for (let i = 0; i < reach / step; i++) {
          const x = step * (i + .5);
          const u = x / reach, v = y / h;
          const edge = small ? .97 : .84 + .15 * sin(v * 6 + side);
          const falloff = small ? sin(u * PI) : .5 + .5 * cos(PI * min(1, u / edge));
          if (falloff < .04) continue;
          const angle = u * 4.7 + side * 2.1;
          const warm = falloff > .43 && (i * 19 + j * 7 + 2 * side) % 37 === 0;
          marks.push({x: side ? w - x : x, y: side ? h - y : y, u, v, angle, falloff, warm});
        }
      }
    }
    return time => {
      const t = time * (small ? .24 : .38);
      const paths = Array.from({length: 10}, () => new Path2D());
      for (const m of marks) {
        const a = m.angle + t;
        const d = m.v - .5 - .29 * cos(a) - .1 * sin(3 * m.v - t * .48);
        const weight = Math.sqrt(m.falloff) / (1 + 27 * d * d);
        const length = min(step * .36, 5.5) * (.08 + weight);
        const theta = .46 * PI * sin(a) + .82 * sin(4.4 * d + m.u * 2 - t * .56);
        const dx = length * cos(theta), dy = length * sin(theta);
        const path = paths[m.warm ? 9 : min(8, Math.floor(m.falloff * 9))];
        path.moveTo(m.x - dx, m.y - dy);
        path.lineTo(m.x + dx, m.y + dy);
      }
      c.lineCap = 'round';
      for (let i = 0; i < 9; i++) ink(c, paths[i], blue, .04 + .058 * i, small ? 1.22 : 1.45);
      ink(c, paths[9], amber, .74, small ? 1.55 : 1.85);
    };
  }

  // Let the points drift. A fine arc forms when two nearby points approach each other.
  function affinity(c, w, h, small) {
    const pitch = small ? max(36, w * .045) : max(56, min(w * .07, h * .145), Math.sqrt(w * h / 120));
    const range = 1.67 * pitch;
    const points = [];
    const columns = Math.round(w / pitch);
    const rows = small ? 2 : Math.round(h / pitch);
    for (let j = 0; j < rows; j++) {
      for (let i = 0; i < columns; i++) {
        const phase = 33.61 * i + j * 64.39;
        const x = (i + .46 + .26 * sin(phase)) / columns;
        const y = (j + .51 + .26 * cos(phase * 3.37)) / rows;
        if (small ? Math.abs(.5 - x) < .21 : Math.abs(.5 - x) < .21 && Math.abs(.5 - y) < .25) continue;
        if (cos(phase * 3.1) < -.59) continue;
        const accent = (i + 3 * j) % 6 === 0;
        points.push({
          cx: x * w, cy: y * h, phase, accent,
          size: (small ? .75 : 1) * (accent ? 3.1 : 2 + .85 * sin(phase)),
          incoming: 0,
        });
      }
    }
    // Assign each point one possible path to a later point. Paths cannot form a closed loop.
    const links = [];
    for (let i = 0; i < points.length; i++) {
      const p = points[i];
      let closest = null, best = range * 1.13;
      for (let j = i + 1; j < points.length; j++) {
        const q = points[j];
        if (q.incoming >= 2) continue;
        const distance = Math.hypot(p.cx - q.cx, p.cy - q.cy) + q.incoming * pitch * .52;
        if (distance < best) {
          best = distance;
          closest = q;
        }
      }
      if (closest) {
        closest.incoming++;
        links.push([p, closest]);
      }
    }

    return time => {
      const t = time * (small ? .135 : .21);
      for (const p of points) {
        p.x = p.cx + pitch * .36 * sin(t + p.phase);
        p.y = p.cy + (small ? h * .15 : pitch * .32) * cos(.84 * t + 2.6 * p.phase);
      }
      for (const [p, q] of links) {
        const dx = q.x - p.x, dy = q.y - p.y;
        const distance = Math.hypot(dx, dy) / range;
        if (distance >= 1) continue;
        const bend = .28 * sin(p.phase - q.phase + t * .67);
        const path = new Path2D();
        path.moveTo(p.x, p.y);
        path.quadraticCurveTo(p.x + dx / 2 - bend * dy, p.y + dy / 2 + bend * dx, q.x, q.y);
        const alpha = clamp(1.1 - distance) * clamp((1 - distance) * 6);
        ink(c, path, blue, alpha * .68, 1);
        if (p.accent || q.accent) {
          c.setLineDash([pitch * .24, pitch * 2.1]);
          c.lineDashOffset = pitch * (.24 - t * 1.26 % 2.34);
          ink(c, path, amber, alpha, 1.6);
          c.setLineDash([]);
        }
      }
      for (const p of points) {
        c.globalAlpha = p.accent ? 1 : .63 + .21 * sin(t + p.phase);
        c.fillStyle = p.accent ? amber : blue;
        c.beginPath();
        c.arc(p.x, p.y, p.size, 0, turn);
        c.fill();
        if (p.accent) {
          c.beginPath();
          c.arc(p.x, p.y, p.size + 3, 0, turn);
          c.strokeStyle = amber;
          c.globalAlpha = .46;
          c.lineWidth = .85;
          c.stroke();
        }
      }
    };
  }

  return {intaglio, glass, current, affinity};
})();
