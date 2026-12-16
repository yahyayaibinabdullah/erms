// These studies use only soft edges. The browser can scale a small canvas to the preview size.
const quietStudies = (() => {
  'use strict';

  const blue = '#268bd2', sky = '#69b4df', gold = '#f1b642', white = '#ffffff';
  const {sin, cos} = Math;

  // Keep the same tint as the light fades.
  function stops(gradient, values) {
    for (const [position, color, alpha] of values) {
      const opacity = Math.round(255 * alpha).toString(16).padStart(2, '0');
      gradient.addColorStop(position, color + opacity);
    }
    return gradient;
  }

  function wash(c, color, x, y, rx, ry, opacity) {
    c.save();
    c.translate(x, y);
    c.scale(rx, ry);
    c.fillStyle = stops(c.createRadialGradient(0, 0, 0, 0, 0, 1), [
      [0, color, opacity], [.26, color, opacity * .86],
      [.64, color, opacity * .28], [1, color, 0],
    ]);
    c.fillRect(-1, -1, 2, 2);
    c.restore();
  }

  // Broad areas of colour move at different speeds. No edge crosses the sign-in form.
  function mist(c, w, h, small) {
    return time => {
      const t = time * (small ? .11 : .16);
      c.scale(w, h);
      const rx = small ? .26 : .48, ry = small ? 1.5 : .88;
      wash(c, blue, .12 + .095 * sin(t), .18 + .21 * sin(t * .73), rx, ry, .20);
      wash(c, gold, .09 + .10 * cos(t * .85), .98 - .14 * sin(t), rx * .89, ry * .82, .15);
      wash(c, white, .52 - .19 * sin(t * .91), .38 + .24 * cos(t), .54, 1, .86);
      wash(c, sky, .91 - .12 * cos(t * .67), .74 - .23 * sin(t * .88), rx, ry, .31);
      wash(c, white, .78 + .07 * sin(t), .06 - .09 * cos(t), rx * .8, ry * .68, .84);
    };
  }

  // A wide reflection changes its angle and width.
  function satin(c, w, h, small) {
    return time => {
      const t = time * (small ? .105 : .155);
      const tilt = (small ? .065 : .29) + (small ? .012 : .055) * sin(t * .76);
      const slide = .043 * cos(t + 1.2);
      const start = slide - tilt / 2;
      const length = (1 + tilt) / (1 + tilt * tilt);
      c.scale(w, h);
      c.fillStyle = stops(c.createLinearGradient(start, 0, start + length, length * tilt), [
        [0, sky, .05], [.13, sky, .18], [.202 + slide, blue, .115],
        [.24 + slide, white, .58], [.31, white, .77], [.48, white, 0],
        [.56, white, 0], [.71 - slide, sky, .14], [.77 - slide, blue, .12],
        [.815 - slide, white, .6], [.89, gold, .055], [1, white, .41],
      ]);
      c.fillRect(0, 0, 1, 1);
    };
  }

  // Keep the lights near the margins. Each light follows a short path.
  function drift(c, w, h, small) {
    const radius = small ? Math.min(10, h * .16) : Math.min(36, w * .033, h * .049);
    const lights = small ? [
      [.12, .22, .70, blue], [.17, .63, 1, sky], [.205, .41, .47, gold],
      [.78, .35, .62, sky], [.815, .68, .82, blue], [.87, .23, .63, gold],
    ] : [
      [.055, .19, .89, sky], [.122, .25, .31, blue], [.23, .08, .54, white],
      [.13, .71, .64, gold], [.19, .85, 1.12, white], [.055, .91, .39, blue],
      [.41, .91, .32, sky], [.63, .13, .43, sky], [.827, .19, 1.04, white],
      [.88, .29, .44, gold], [.962, .4, .72, sky], [.82, .79, .87, sky],
      [.915, .85, .39, blue],
    ];
    const lightGradients = lights.map(([,,,color]) => {
      const a = color === white ? .96 : color === blue ? .28 : .35;
      return stops(c.createRadialGradient(0, 0, 0, 0, 0, 1), [
        [0, color, a], [.46, color, a * .88], [.74, color, a * .43], [1, color, 0],
      ]);
    });
    return time => {
      const t = time * (small ? .105 : .15);
      wash(c, sky, w * .9, 0, w * .43, h, .11);
      wash(c, white, w * .08, h * .84, w * .42, h * .8, .59);
      lights.forEach(([x, y, size], i) => {
        const phase = t * (1 + .24 * size) + i * 2.36;
        const r = radius * size;
        c.save();
        c.translate(w * x + radius * 1.15 * sin(phase), h * y + radius * 1.34 * cos(phase * .81));
        c.scale(r, r);
        c.fillStyle = lightGradients[i];
        c.globalAlpha = .79 + .21 * cos(phase);
        c.fillRect(-1, -1, 2, 2);
        c.restore();
      });
    };
  }

  // Show a narrow part of each halo. The centres stay outside the preview.
  function halo(c, w, h, small) {
    const left = stops(c.createRadialGradient(0, 0, 0, 0, 0, 1), [
      [0, sky, 0], [.64, sky, .09], [.78, sky, .22], [.835, blue, .13],
      [.852, white, .71], [.89, white, .24], [1, white, 0],
    ]);
    const right = stops(c.createRadialGradient(0, 0, 0, 0, 0, 1), [
      [0, sky, .06], [.62, sky, .20], [.775, blue, .12], [.795, white, .7],
      [.818, gold, .065], [.89, gold, 0], [1, white, 0],
    ]);
    function arc(x, y, rx, ry, gradient) {
      c.save();
      c.translate(x * w, y * h);
      c.scale(rx * w, ry * h);
      c.fillStyle = gradient;
      c.fillRect(-1, -1, 2, 2);
      c.restore();
    }
    return time => {
      const t = time * (small ? .09 : .14);
      const height = small ? 2.35 : .99;
      arc(-.23, 1.17 + .075 * cos(t), .61 + .04 * sin(t), height, left);
      arc(1.18, -.18 + .061 * sin(t * .85), .56 + .045 * cos(t * .92), height * .94, right);
    };
  }

  return {mist, satin, drift, halo};
})();
