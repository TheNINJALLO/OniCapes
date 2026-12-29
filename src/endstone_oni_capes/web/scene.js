"use strict";
// Pixel landscape and an orthographic turntable, both drawn on the device.
const $ = id => document.getElementById(id);
const skies = [
  ['#1a254b', '#814a76', '#ffbf72', '#87566f', '#3d3056', '#241f3b', '#14182c'],
  ['#102443', '#275783', '#a1dde4', '#45648b', '#203f63', '#132941', '#0a192f'],
  ['#162544', '#556798', '#ffa787', '#6a5b85', '#3a4166', '#222e4e', '#141b30'],
  ['#201b42', '#714569', '#fb9163', '#80506a', '#473055', '#231c40', '#130f26'],
  ['#193b45', '#368179', '#e5dea0', '#468788', '#235361', '#153842', '#0c222b']
];

function land(target, theme, pivot) {
  const w = target.width,
    h = target.height,
    c = target.getContext('2d'),
    S = skies[theme],
    u = Math.round(w * pivot);
  let seed = 7;

  function random() {
    seed = seed * 16807 % 2147483647;
    return seed / 2147483647
  }

  function r(x, y, dx, dy, col) {
    c.fillStyle = col;
    c.fillRect(Math.round(x), Math.round(y), Math.ceil(dx), Math.ceil(dy))
  }
  let sky = c.createLinearGradient(0, 0, 0, h * .77);
  S.slice(0, 3).forEach((s, i) => sky.addColorStop(i / 2, s));
  r(0, 0, w, h, sky)
  const winter = theme === 1;
  for (let m = 0; m < w * .2; m++) {
    let x = random() * w,
      y = random() * h * .48;
    r(x, y, 1, 1, '#edf8ffae');
    if (m % 8 === 0) {
      r(x - 1, y, 3, 1, '#fff6c6b5');
      r(x, y - 1, 1, 3, '#fff6c6b5')
    }
  }
  if (winter || theme === 4) {
    for (let k = 0; k < 2; k++)
      for (let x = 0; x < w; x += 2) {
        let y = h * (.29 + .08 * Math.sin(x * .052) + .08 * Math.sin(x * .022 + k));
        let g = c.createLinearGradient(0, y - 33, 0, y);
        g.addColorStop(0, '#38bcb500');
        g.addColorStop(.92, k ? '#56dcac52' : '#52ecbe7a');
        g.addColorStop(1, '#91fad7ae');
        r(x, y - 33, 2, 33, g)
      }
  }

  function sun(x, y, d, color) {
    for (let j = -d; j <= d; j++) {
      let v = Math.floor(Math.sqrt(d * d - j * j));
      r(x - v, y + j, v * 2 + 1, 1, color)
    }
  }
  let mx = u + Math.min(43, w * .27),
    my = h * .23;
  sun(mx, my, 18, '#ffffcc0f');
  sun(mx, my, 14, '#ffffcc22');
  sun(mx, my, 11, winter ? '#fffadc' : '#ffebaa');
  for (let i = 0; i < w / 16; i++) {
    const x = random() * w,
      y = h * (.25 + random() * .28);
    r(x, y, random() * 28 + 8, 1, '#fff4db5a');
    r(x + 6, y - 2, random() * 15 + 3, 2, '#ffe7d638')
  }

  function ridge(y, color, offset, snow) {
    const points = [];
    for (let a = -45; a < w + 80; a += Math.floor(16 + random() * 28)) {
      points.push([a, y + ((points.length % 2) ? -1 : 1) * (5 + random() * 12)])
    }
    for (let i = 0; i < points.length - 1; i++) {
      const [left, yl] = points[i], [right, yr] = points[i + 1];
      for (let x = left; x < right; x++) {
        let lh = Math.floor(yl + (yr - yl) * ((x - left) / (right - left)) + 2 * Math.sin(x * .26 + offset) +
          random() * 1.7);
        r(x, lh, 1, h - lh, color);
        if (snow && lh < y + 2) {
          r(x, lh, 1, (y + 4 - lh) * (.26 + random() * .26), yr > yl ? '#eef8ee' : '#a2cae2');
          if (yr > yl) r(x, lh + 8, 1, Math.max(0, (y - lh) * 1.5), '#a8ccde54')
        }
      }
    }
  }
  ridge(h * .48, S[3], 2, true);
  ridge(h * .61, S[4], 0, false);
  // Hall on the ridge
  const tower = (x, y, t) => {
    r(x - 4, y - t, 9, t + 12, S[5]);
    r(x - 2, y - t + 2, 1, 3, '#ffd887');
    r(x + 1, y - t + 2, 1, 3, '#ffd887');
    for (let j = 0; j < 8; j++) r(x - j * .69, y - t - 8 + j, j * 1.42 + 1, 1, S[5]);
    r(x, y - t - 12, 1, 5, S[5]);
    r(x + 1, y - t - 12, 5, 2, '#ff9766')
  }
  let tx = u - 53;
  tower(tx, h * .62, 19);
  tower(tx - 10, h * .63, 10);
  tower(tx + 10, h * .65, 14);
  r(tx - 16, h * .615, 31, 18, S[5]);
  for (let i = 0; i < 5; i++) r(tx - 12 + i * 6, h * .63, 2, 3, '#f4aa5b');
  ridge(h * .78, S[5], 2, false);

  function pine(x, y, size, col) {
    r(x - 1, y - size, 2, size + 3, col);
    for (let j = 0; j < 5; j++) {
      let dy = y - size + size * j * .155,
        l = size * (.16 + .022 * j),
        d = size * (.075 + .023 * j);
      for (let t = 0; t < l; t++) {
        let a = d * t / l;
        r(x - a, dy + t, 1 + 2 * a, 1, col);
        if (winter && size > 12 && t > l / 2 && t < l * .82) r(x - a, dy + t, 1.3, 1, '#9fcbd098')
      }
    }
  }
  for (let layer = 0; layer < 2; layer++)
    for (let x = 0; x < w; x += 3 + random() * 6) {
      let a = Math.min(1, Math.abs(x - u) / Math.min(w / 2, 112));
      let y = h * (.79 + .12 * layer - .1 * a) - 4 * Math.cos(x * .07);
      r(x, y, 16, h, S[5 + layer]);
      pine(x, y, Math.floor(6 + (14 + layer * 24) * random() * a + layer * 3), S[5 + layer])
    }
  for (let i = 0; i < w * .45; i++) {
    let x = random() * w,
      y = h * (.15 + random() * .75);
    r(x, y, i % 14 === 0 ? 2 : 1, 1, winter ? '#e2f6ff96' : '#ffbb7bba')
  }
}

function stage(where, item, theme = 1, hero = false, small = false, rotation = 20) {
  let bg = where.querySelector('.land'),
    model = where.querySelector('.model');
  if (!bg || !model) return;
  const aspect = where.clientWidth / Math.max(1, where.clientHeight);
  const pivot = hero && window.innerWidth > 780 ? .742 : .5;
  const id = [aspect, theme, pivot].join('/');
  if (bg.dataset.key !== id) {
    bg.height = 120;
    bg.width = Math.max(84, Math.round(120 * aspect));
    land(bg, theme, pivot);
    bg.dataset.key = id
  }
  const left = pivot * 100;
  model.style.left = left + '%';
  let cx = 166,
    base = 292,
    phi = rotation * Math.PI / 180,
    C = Math.cos(phi),
    S = Math.sin(phi);
  let c = model.getContext('2d');
  c.clearRect(0, 0, 332, 344);
  let k = 7.72;

  function proj(x, y, z) {
    let a = x * C + z * S,
      b = z * C - x * S;
    return [cx + a * k, base - y * k + b * k * .228]
  }

  function path(points, col, line = true) {
    c.beginPath();
    for (let i = 0; i < points.length; i++) c.lineTo(...points[i]);
    c.closePath();
    c.fillStyle = col;
    c.fill();
    if (line) {
      c.strokeStyle = col;
      c.lineWidth = .65;
      c.stroke()
    }
  }
  // Stone display stand with a brass rim
  for (let j = 0; j < 5; j++) {
    let r = [109, 109, 109, 103, 96][j];
    c.beginPath();
    c.ellipse(cx, base + [16, 11, 6, 4, 3][j], r, 23, 0, 0, Math.PI * 2);
    c.fillStyle = ['#091427', '#815231', '#ffc477', '#8998ac', '#35405a'][j];
    c.fill()
  }
  c.beginPath();
  c.ellipse(cx, base + 4, 62, 13, 0, 0, Math.PI * 2);
  c.fillStyle = '#101828';
  c.fill();
  const tint = (hex, f) => '#' + hex.slice(1).match(/../g).map(a => Math.min(255, Math.round(parseInt(a, 16) *
    f)).toString(16).padStart(2, '0')).join('');

  function cub(x, y, z, a, b, d, hue, hi = 1.24) {
    let l = x - a / 2,
      r = x + a / 2,
      p = z - d / 2,
      q = z + d / 2,
      t = y + b;
    const P = (...a) => proj(...a);
    let view = C >= 0 ? q : p,
      u = S >= 0 ? l : r;
    path([P(l, y, view), P(r, y, view), P(r, t, view), P(l, t, view)], hue);
    path([P(u, y, p), P(u, y, q), P(u, t, q), P(u, t, p)], tint(hue, .68));
    path([P(l, t, p), P(l, t, q), P(r, t, q), P(r, t, p)], tint(hue, hi))
  }
  const black = '#151b2b',
    coal = '#26334c',
    steel = '#415276',
    blue = '#51668b',
    gold = '#f5bf65',
    oak = '#8e4d32',
    copper = '#c88a49',
    red = '#bb4249';

  function leg(s) {
    let x = 2.12 * s;
    cub(x, 0, -.35, 3.97, 4.2, 5.15, black);
    cub(x, .9, -.35, 4, 1, 5.2, coal);
    cub(x, 4, 0, 4, 1.1, 4.9, copper);
    cub(x, 5, 0, 3.87, 7, 4, coal);
    cub(x, 7, 0, 4, .9, 4.3, black)
  }

  function arm(s) {
    let x = 6.51 * s;
    cub(x, 11, 0, 4, 11.6, 4.25, coal);
    cub(x, 10.8, 0, 3.99, 2.7, 4.4, black);
    cub(x, 13, 0, 4.25, 1.2, 4.75, gold);
    cub(x, 14, 0, 4.28, 3.3, 4.65, steel);
    cub(x, 15.9, 0, 4.45, .6, 4.8, blue);
    cub(x, 18, 0, 4.22, 2, 4.5, black);
    cub(x, 19.3, 0, 4.64, 2.95, 5.05, steel);
    cub(x, 19.6, 0, 4.69, .69, 5.16, copper);
    cub(x, 22, 0, 4.9, .78, 5.25, gold)
  }

  function cape() {
    const canvas = document.createElement('canvas');
    canvas.width = 10;
    canvas.height = 16;
    const g = canvas.getContext('2d');
    if (!item.image.width) return;
    g.drawImage(item.image, C < 0 ? 12 : 1, 1, 10, 16, 0, 0, 10, 16);
    const data = g.getImageData(0, 0, 10, 16).data;

    function p(x, y, z = 0) {
      return proj(x - 5, 22.15 - y, 2.98 + .281 * y + z)
    }
    if (S !== 0) {
      let x = S > 0 ? 0 : 10;
      path([p(x, 0, -.6), p(x, 0), p(x, 16), p(x, 16, -.6)], '#27354b')
    }
    for (let y = 0; y < 16; y++)
      for (let x = 0; x < 10; x++) {
        let n = (y * 10 + x) * 4;
        if (!data[n + 3]) continue;
        let hue = '#' + [...data.slice(n, n + 3)].map(q => q.toString(16).padStart(2, '0')).join('');
        path([p(x, y), p(x + 1, y), p(x + 1, y + 1), p(x, y + 1)], tint(hue, ([0, 9].includes(x) ? .84 : y ===
          0 ? 1.2 : 1)), true)
      }
  }
  const near = S >= 0 ? -1 : 1;
  if (C < 0) cape();
  leg(-near);
  leg(near);
  arm(-near);
  cub(0, 11, 0, 8.2, 11, 4.4, coal);
  cub(0, 11.8, 0, 8.4, 1.4, 4.6, oak);
  cub(0, 12, 0, 2, .96, 4.75, gold);
  if (C < 0) {
    cub(0, 15, -2.3, 1.8, 6, .42, steel);
    cub(0, 19, -2.46, 2.4, 1.25, .4, gold)
  }
  if (C > 0 && Math.abs(C) < .72) cape();
  arm(near);
  cub(0, 21.7, 0, 8.8, 1.55, 5.55, red);
  cub(0, 22.74, 0, 8.95, .6, 5.6, '#f36651');
  if (C >= .72) cape();
  cub(0, 23.3, 0, 8.6, 8.25, 8.53, coal);
  cub(0, 23.6, 0, 8.69, 1.08, 8.65, black);
  if (C < 0) {
    cub(0, 25.1, -4.32, 8.6, 2.55, .36, black);
    for (let s of [-1, 1]) cub(2.3 * s, 26, -4.56, 2, 1, .24, '#ffeaa3')
  }
  if (C > 0) {
    cub(0, 24.6, 4.36, 2.25, 5.65, .29, steel);
    cub(0, 24.3, 4.5, 1.35, 1.02, .36, copper)
  }
  cub(0, 28.25, 0, 8.8, 1, 8.79, copper);
  cub(0, 29, 0, 8.92, 1.05, 8.87, gold);
  cub(0, 30.1, 0, 7.8, 1.3, 7.8, steel);
  for (let x of [-3.93, 0, 3.93]) {
    cub(x, 29.5, 4, 1.13, x ? 1.9 : 2.4, 1.06, gold);
    cub(x, 29.5, -4, 1.13, x ? 1.9 : 2.4, 1.06, gold)
  }
  for (let x of [-4, 4]) cub(x, 29.45, 0, 1.04, 1.92, 1.4, gold)
}

function sceneBody() {
  return '<canvas class="land" aria-hidden="true"></canvas><canvas width="332" height="344" class="model" role="img" aria-label="Turnable 3D cape on a crowned mannequin"></canvas>'
}

function swatch(item) {
  if (item.custom) return item.image.toDataURL();
  return item.image.src;
}
