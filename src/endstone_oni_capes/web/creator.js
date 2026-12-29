"use strict";

let session = "",
  slots = [],
  info = [],
  slot = 0;
let angle = 22,
  sending = false,
  hintT, addressHours = 0;

function tip(message) {
  clearTimeout(hintT);
  $("toast").textContent = message;
  $("toast").classList.add("up");
  hintT = setTimeout(() => $("toast").classList.remove("up"), 4400);
}

function closePreview() {
  $("pop").close()
}

function modal(title, body) {
  $("pop").innerHTML = '<div class="row between"><h2 id="popTitle">' + esc(title) + '</h2>' + circle('close',
    'X', 'Close') + '</div>' + body;
  if (!$("pop").open) $("pop").showModal();
}

function drawStage() {
  let c = editorCape();
  if (face) {
    const image = surface();
    image.getContext("2d").drawImage(c.image, 12, 1, 10, 16, 1, 1, 10, 16);
    c = {
      image
    };
  }
  stage($("scene"), c, 0, false, true, angle);
}

function redraw() {
  builder();
  drawStage();
}

function slotCount() {
  return info.length || 1
}

function flags(n) {
  const state = info[n];
  if (!state) return "Draft";
  if (state.status === "pending") return "In review";
  if (state.status === "rejected") return "Revise";
  if (state.wait_seconds) return Math.ceil(state.wait_seconds / 86400) + " days left";
  return state.status === "approved" ? "Redesign" : "New design";
}

function slotsPanel() {
  if (!info.length) return pair();
  const rows = info.map((entry, i) => btn("slot:" + i, tile(slots[i], 18) + '<span>Slot ' + (i + 1) +
    '<small>' + flags(i) + '</small></span>', "", slot === i ? "on" : "")).join("");
  modal("Your design slots", '<p>' + addressHours +
    ' active hours. New slots unlock at 25, 100 and 250 hours. A build contest win adds one bonus slot.</p><div class="slotgrid">' +
    rows +
    '</div><p>You can submit one design per code. Save your other drafts as PNG files before leaving.</p>' +
    btn("close", "Back to editor", "", "gold wide"));
}

function pair() {
  modal("Link your player",
    '<p>In the wardrobe, open <b>My designs</b> and choose a slot. Enter the private code shown there. It expires after one hour.</p><label for="code">One-use code</label><input id="code" class="field" placeholder="XXXX-XXXX" autocomplete="off" maxlength="12" autocorrect="off" autocapitalize="characters" spellcheck="false"><p id="error" role="alert"></p>' +
    btn("connect", "Link player", "Link2", "gold wide") +
    '<small class="note">Only use a code from your own wardrobe. Linking keeps your current draft.</small>');
  $("code").focus();
  $("code").onkeydown = e => {
    if (e.key === "Enter") $("pop").querySelector('[data-do="connect"]').click()
  };
}
async function request(path, authorization, payload) {
  const result = await fetch("/api/creator/" + path, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "Authorization": authorization
    },
    body: JSON.stringify(payload),
    credentials: "omit",
    redirect: "error"
  });
  const body = await result.json();
  if (!result.ok || !body.ok) throw Error(body.error || "Could not contact the server.");
  return body.result;
}
async function loadSlot(entry, i) {
  const image = surface();
  if (entry.png_base64) {
    const source = new Image();
    source.src = "data:image/png;base64," + entry.png_base64;
    await source.decode();
    image.getContext("2d").drawImage(source, 0, 0);
  } else {
    const g = image.getContext("2d");
    g.fillStyle = palette[11];
    g.fillRect(0, 1, 22, 16);
    g.fillRect(1, 0, 20, 1);
  }
  return {
    image,
    name: entry.name || "New design " + (i + 1),
    undo: [],
    redo: [],
    custom: true
  };
}
async function connect() {
  if (sending) return;
  const err = $("error"),
    code = $("code").value.toUpperCase().replace(/[ -]/g, "");
  if (!/^[23456789ABCDEFGHJKMNPQRSTUVWXYZ]{8}$/.test(code)) {
    err.textContent = "Enter the eight characters shown in your wardrobe.";
    return
  }
  sending = true;
  const dialog = $("pop");
  dialog.querySelectorAll("button").forEach(b => b.disabled = true);
  try {
    const data = await request("link", "Submission " + code, {});
    const loaded = await Promise.all(data.slots.map(loadSlot));
    const guest = editorCape();
    slot = data.selected - 1;
    if (guest.undo.length || guest.name !== "Dusk Regent") {
      if (!data.slots[slot].png_base64 || confirm(
          "Keep your current draft in this editor? Cancel to load your saved design instead.")) loaded[
        slot] = guest;
    } else if (!data.slots[slot].png_base64) loaded[slot] = guest;
    session = data.session;
    addressHours = Math.floor(data.seconds / 3600);
    info = data.slots;
    slots = loaded;
    face = 0;
    closePreview();
    redraw();
    tip("Linked · Slot " + (slot + 1) + " of " + info.length);
  } catch (e) {
    err.textContent = e.message
  } finally {
    sending = false;
    dialog.querySelectorAll("button").forEach(b => b.disabled = false)
  }
}

function sendForReview(c) {
  if (!session) return pair();
  const state = info[slot];
  if (state.status === "pending" || state.wait_seconds) {
    return modal(flags(slot), '<p>' + (state.status === "pending" ?
      "Your design is awaiting a staff decision. You will receive a message in game." :
      "You can replace an approved design once every 30 days. Keep experimenting and save a PNG until the slot opens."
    ) + '</p>' + btn("slots", "View slots", "Folder", "gold wide"))
  }
  if (!c.name.trim()) {
    $("capeName").focus();
    return tip("Give this design a name")
  }
  if (!ctx(c).getImageData(1, 1, 10, 16).data.some((v, i) => i % 4 === 3 && v)) return tip(
    "Paint the outer face first");
  modal("Submit for review?", '<div class="summary">' + tile(c, 38) + '<div><h3>' + esc(c.name) +
    '</h3><small>Private design · Slot ' + (slot + 1) +
    '</small></div></div><p>Only you can equip this design after staff approve it. An existing cape stays available until then. Each approval starts a 30-day wait for that slot.</p><label for="credit">Creator credit (optional)</label><input class="field" id="credit" maxlength="80"><label for="description">Note for staff (optional)</label><input class="field" id="description" maxlength="400"><label class="consent"><input id="agree" type="checkbox">I created this artwork or have permission to use it on this server.</label><p id="error" role="alert"></p>' +
    btn("send", "Submit design", "Send", "gold wide"));
  const send = $("pop").querySelector('[data-do="send"]');
  send.disabled = true;
  $("agree").onchange = () => send.disabled = !$("agree").checked;
}
async function send(c) {
  if (sending || !$("agree")?.checked || !session) return;
  sending = true;
  const dialog = $("pop");
  dialog.querySelectorAll("input,button").forEach(b => b.disabled = true);
  try {
    const metadata = {
      name: c.name.trim(),
      author: $("credit").value.trim(),
      description: $("description").value.trim()
    };
    await request("submit", "Creator " + session, {
      metadata,
      slot: slot + 1,
      rights: true,
      png_base64: c.image.toDataURL().split(",")[1]
    });
    $("toast").classList.remove("up");
    session = "";
    info[slot].status = "pending";
    info[slot].note = "";
    redraw();
    modal("Sent for review",
      "<p>Staff received your design. Watch for a message in game. Once approved, open <b>My designs → Wear designs</b> to equip it.</p><p>Save any other drafts now. A new wardrobe code is required for another submission.</p>" +
      btn("close", "Back to editor", "Check", "gold wide"));
  } catch (e) {
    $("error").textContent = e.message
  } finally {
    sending = false;
    dialog.querySelectorAll("button,input").forEach(b => b.disabled = false)
  }
}

const esc = s => String(s).replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;')
  .replaceAll('"', '&quot;');

function ic(name, n = 19) {
  return `<svg width="${n}" height="${n}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true">${ICONS[name]||""}</svg>`
}

function btn(id, label, icon = '', style = '', hint = '') {
  return '<button data-do="' + id + '" class="' + style + '" ' + (hint ? 'title="' + esc(hint) +
    '" aria-label="' + esc(hint) + '"' : '') + '>' + (icon ? ic(icon) : '') + label + '</button>'
}

function tile(item, n = 30) {
  return '<span class="swatch" data-size="' + n + '"><img alt="" src="' + swatch(item) + '"></span>'
}

function title(label, text, sub = '') {
  return '<div class="title"><div><div class="brow">' + label + '</div><h1>' + text + '</h1></div>' + sub +
    '</div>'
}

function circle(id, icon, hint) {
  return btn(id, '', icon, 'square', hint)
}

function turnControls() {
  return '<div class="spin">' + circle('left', 'RotateCcw', 'Turn left') + btn('rear', 'Back view', '',
    'rear') + circle('right', 'RotateCw', 'Turn right') + '</div>'
}
const palette = ['#ffd174', '#ffebbb', '#ee7356', '#c83757', '#9052a6', '#7066d3', '#4d88e3', '#70ddcf',
  '#2eaa94', '#245a76', '#334675', '#1e2a50', '#0f172d', '#7187a9', '#c0d9f2', '#f8fafb'
];
const sample = ['0011111100', '0399999930', '39bbbbbb93', '3bb7bb7bb3', '3bbb77bbb3', '31bb11bb13',
  '3001001003', '3b00aa00b3', '3b0a77a0b3', '3b000000b3', '39bbbbbb93', '3b9b77b9b3', '3bb9779bb3',
  'b3bb99bb3b', 'bb30bb03bb', 'bbb3003bbb'
];
let face = 0,
  mirror = false,
  tool = 0,
  ink = palette[0],
  stroke = null,
  frame = 0;

function surface(w = 64, h = 32) {
  let t = document.createElement('canvas');
  t.width = w;
  t.height = h;
  return t
}

function ctx(c) {
  return c.image.getContext('2d', {
    willReadFrequently: true
  })
}

function updateEdges(c) {
  let g = ctx(c);
  for (let [x, y, w, h, a, b] of [
      [1, 1, 1, 16, 0, 1],
      [10, 1, 1, 16, 11, 1],
      [1, 1, 10, 1, 1, 0],
      [1, 16, 10, 1, 11, 0]
    ]) g.putImageData(g.getImageData(x, y, w, h), a, b);
}

function editorCape() {
  if (slots[slot]) return slots[slot];
  let c = {
    image: surface(),
    name: "Dusk Regent",
    custom: true,
    undo: [],
    redo: []
  };
  let g = ctx(c);
  sample.forEach((line, y) => [...line].forEach((v, x) => {
    let j = parseInt(v, 16);
    g.fillStyle = palette[j];
    g.fillRect(x + 1, y + 1, 1, 1);
    g.fillStyle = palette[({
      0: 9,
      1: 7,
      3: 0,
      7: 1
    })[j] ?? j];
    g.fillRect(x + 12, y + 1, 1, 1);
  }));
  updateEdges(c);
  return slots[slot] = c;
}
const toolsList = [
  ['Pencil', 'Pencil'],
  ['Eraser', 'Eraser'],
  ['PaintBucket', 'Fill'],
  ['Pipette', 'Pick a color']
];

function builder() {
  let c = editorCape(),
    state = flags(slot),
    action = !session ? 'Link to submit' : info[slot].status === 'pending' ? 'View status' : info[slot]
    .wait_seconds ? 'Redesign options' : 'Submit for review';
  $('main').innerHTML = title('CREATOR STUDIO', 'Cape builder', '<div class="row slotinfo">' + (info.length ?
      btn('slots', 'Slot ' + (slot + 1) + ' / ' + slotCount() + ' ' + ic('ChevronDown', 15), 'Folder',
        'muted') : btn('pair', 'Link player', 'Link2', 'gold')) + '</div>') +
    '<div class="bench"><section class="pane editarea">' +
    '<div class="toolhead"><div class="seg">' + ['Outer', 'Inner'].map((name, i) => btn('face:' + i, name, '',
      i === face ? 'on' : '')).join('') + '</div><div class="row edits">' + circle('copy', 'Copy',
      'Copy current face to the other side') + circle('undo', 'Undo2', 'Undo') + circle('redo', 'Redo2',
      'Redo') + '</div></div>' +
    '<div class="desk"><div class="tools">' + toolsList.map(([icon, name], i) => circle('tool:' + i, icon,
      name)).join('') + circle('mirror', 'FlipHorizontal2', 'Mirror strokes') + circle('blank', 'Trash2',
      'Clear this face') + '</div>' +
    '<div class="canvaswrap"><div class="paper"><canvas width="10" height="16" id="paper" aria-label="Draw on the ' +
    (face ? 'inner' : 'outer') + ' face"></canvas></div><small class="size">10 × 16 pixels</small></div>' +
    '<div class="inkset"><div class="brow">Palette</div><div class="colors">' + palette.map((col, i) =>
      '<button class="color" data-do="color:' + i + '" aria-label="Select ' + col + '" ></button>').join('') +
    '</div><label class="moreink" title="Choose a custom color"><input type="color" id="ink" value="' + ink +
    '" aria-label="Custom color">' + ic('Palette') + '<small>Custom</small></label></div></div>' +
    '<div class="editorfoot">' + btn('import', 'Import PNG', 'Upload', 'link') + btn('export', 'Save PNG',
      'Download', 'link') + '</div></section>' +
    '<section class="pane tryon"><div id="scene" class="stage">' + sceneBody() + '<span class="live">' + ic(
      'Eye', 16) + (face ? ' Inner view' : ' Preview') + '</span>' + turnControls() + '</div>' +
    '<div class="submit"><div class="row between"><label for="capeName">Design name</label><span class="state">' +
    ic(info[slot]?.status === 'pending' ? 'Hourglass' : 'Pencil', 14) + state + '</span></div>' +
    '<p id="feedback" hidden></p><input id="capeName" maxlength="80" placeholder="Name your cape" value="' +
    esc(c.name) + '" autocomplete="off">' + btn('submit', action, session ? 'Send' : 'Link2', 'gold wide') +
    '<small class="note">Save a PNG before closing to keep your draft.</small></div></section></div>';
  document.querySelectorAll('.color').forEach((el, i) => el.style.setProperty('--color', palette[i]));
  if (info[slot]?.note) {
    $('feedback').hidden = false;
    $('feedback').textContent = 'Staff feedback · ' + info[slot].note
  }
  $('capeName').oninput = e => c.name = e.target.value;
  $('ink').oninput = e => chooseInk(e.target.value);
  let t = $('paper');
  stroke = null;
  t.onpointerdown = e => {
    if (stroke || e.button !== 0) return;
    e.preventDefault();
    let pos = cell(e);
    if (tool === 3) {
      sampleInk(c, pos);
      return
    }
    remember(c);
    t.setPointerCapture(e.pointerId);
    if (tool === 2) {
      bucket(c, pos);
      if (mirror) bucket(c, [9 - pos[0], pos[1]]);
      sync(c);
      return
    }
    stroke = {
      id: e.pointerId,
      last: pos
    };
    mark(c, pos, pos);
    sync(c)
  };
  t.onpointermove = e => {
    if (!stroke || stroke.id !== e.pointerId) return;
    let pos = cell(e);
    if (pos[0] === stroke.last[0] && pos[1] === stroke.last[1]) return;
    mark(c, stroke.last, pos);
    stroke.last = pos;
    sync(c)
  };
  t.onpointerup = t.onpointercancel = t.onlostpointercapture = e => {
    if (stroke && stroke.id === e.pointerId) stroke = null
  };
  sync(c)
}

function cell(e) {
  let r = $('paper').getBoundingClientRect();
  return [Math.min(9, Math.max(0, Math.floor((e.clientX - r.left) * 10 / r.width))), Math.min(15, Math.max(0,
    Math.floor((e.clientY - r.top) * 16 / r.height)))]
}
const off = () => face ? 12 : 1;

function activeTools() {
  let flag = (el, active) => {
    el.classList.toggle('on', active);
    el.setAttribute('aria-pressed', String(active))
  };
  document.querySelectorAll('.tools [data-do^="tool:"]').forEach((b, i) => flag(b, tool === i));
  flag(document.querySelector('[data-do="mirror"]'), mirror);
  document.querySelectorAll('.color').forEach((b, i) => flag(b, ink === palette[i]));
  $('ink').value = ink;
  document.querySelector('.moreink').style.setProperty('--ink', ink);
}

function chooseInk(col) {
  ink = col;
  if (tool !== 2) tool = 0;
  activeTools()
}

function sync(c) {
  let board = $('paper');
  if (!board) return;
  let g = board.getContext('2d');
  g.clearRect(0, 0, 10, 16);
  g.drawImage(c.image, off(), 1, 10, 16, 0, 0, 10, 16);
  activeTools();
  for (let key of ['undo', 'redo']) document.querySelector('[data-do="' + key + '"]').disabled = !c[key]
    .length;
  if (!frame) frame = requestAnimationFrame(() => {
    frame = 0;
    drawStage()
  })
}

function sampleInk(c, [x, y]) {
  const [r, g, b, a] = ctx(c).getImageData(off() + x, 1 + y, 1, 1).data;
  if (!a) return tip('That pixel is transparent');
  chooseInk('#' + [r, g, b].map(k => k.toString(16).padStart(2, '0')).join(''));
}

function mark(c, from, to) {
  const g = ctx(c),
    dx = to[0] - from[0],
    dy = to[1] - from[1],
    n = Math.max(1, Math.abs(dx), Math.abs(dy));
  g.fillStyle = ink;
  for (let t = 0; t <= n; t++) {
    let x = from[0] + Math.round(dx * t / n),
      y = from[1] + Math.round(dy * t / n);
    for (let p of mirror ? [x, 9 - x] : [x]) g[tool === 1 ? 'clearRect' : 'fillRect'](off() + p, 1 + y, 1, 1);
  }
  if (!face) updateEdges(c);
}

function bucket(c, [x, y]) {
  const g = ctx(c),
    area = g.getImageData(off(), 1, 10, 16),
    pixels = new Uint32Array(area.data.buffer);
  let pos = x + y * 10,
    old = pixels[pos],
    stack = [pos],
    change = new Uint8ClampedArray([...ink.slice(1).match(/../g).map(i => parseInt(i, 16)), 255]),
    target = new Uint32Array(change.buffer)[0];
  if (old === target) return;
  while (stack.length) {
    let i = stack.pop();
    if (pixels[i] !== old) continue;
    pixels[i] = target;
    if (i % 10) stack.push(i - 1);
    if (i % 10 < 9) stack.push(i + 1);
    if (i > 9) stack.push(i - 10);
    if (i < 150) stack.push(i + 10)
  }
  g.putImageData(area, off(), 1);
  if (!face) updateEdges(c);
}

function snapshot(c) {
  return {
    data: ctx(c).getImageData(0, 0, 64, 32),
    face
  }
}

function remember(c) {
  c.undo.push(snapshot(c));
  if (c.undo.length > 100) c.undo.shift();
  c.redo = []
}

function recall(c, key) {
  if (!c[key].length) return;
  let prior = c[key].pop();
  c[key === 'undo' ? 'redo' : 'undo'].push(snapshot(c));
  ctx(c).putImageData(prior.data, 0, 0);
  if (face !== prior.face) {
    face = prior.face;
    redraw(key)
  } else sync(c);
}

function editAction(a, s, key) {
  if (a === 'close') return closePreview();
  if (a === 'pair') return pair();
  if (a === 'connect') return connect();

  let c = editorCape(),
    i = +s,
    g = ctx(c);
  switch (a) {
    case 'slots':
      return slotsPanel();
    case 'slot':
      slot = i;
      face = 0;
      closePreview();
      return redraw();
    case 'rear':
    case 'left':
    case 'right':
      angle = a === 'rear' ? 0 : (angle + (a === 'left' ? -30 : 30) + 360) % 360;
      return drawStage();
    case 'face':
      face = i;
      return redraw(key);
    case 'tool':
      tool = i;
      activeTools();
      return;
    case 'color':
      return chooseInk(palette[i]);
    case 'mirror':
      mirror = !mirror;
      activeTools();
      return tip(mirror ? 'Mirror on · Paint both sides at once' : 'Mirror off');
    case 'undo':
    case 'redo':
      return recall(c, a);
    case 'copy':
      remember(c);
      g.putImageData(g.getImageData(off(), 1, 10, 16), face ? 1 : 12, 1);
      if (face) updateEdges(c);
      sync(c);
      return tip('Copied to the ' + (face ? 'outer' : 'inner') + ' face');
    case 'blank':
      remember(c);
      g.clearRect(off(), 1, 10, 16);
      if (!face) updateEdges(c);
      sync(c);
      return tip('Face cleared · Undo to restore');
    case 'import':
      return $('file').click();
    case 'export': {
      let a = document.createElement('a');
      a.download = (c.name.trim().replace(/[^A-Za-z0-9_-]+/g, '-') || 'OniCape') + '.png';
      a.href = c.image.toDataURL('image/png');
      a.click();
      return
    }
    case 'submit':
      return sendForReview(c);
    case 'send':
      return send(c);
  }
}
$('file').onchange = async e => {
  const file = e.target.files[0];
  if (!file) return;
  e.target.value = '';

  let c = editorCape();
  try {
    let head = new DataView(await file.slice(0, 24).arrayBuffer());
    if (file.size > 262144 || head.byteLength < 24 || head.getUint32(0) !== 0x89504e47 || head.getUint32(
        16) !== 64 || head.getUint32(20) !== 32) throw Error();
    const img = await createImageBitmap(file);
    if (img.width !== 64 || img.height !== 32) throw Error();
    if (c !== editorCape()) {
      img.close();
      return
    }
    remember(c);
    let g = ctx(c);
    g.clearRect(0, 0, 64, 32);
    g.drawImage(img, 0, 0);
    img.close();
    face = 0;
    redraw();
    tip('PNG loaded · Undo to restore your last design')
  } catch (err) {
    console.warn('Import:', String(err));
    tip('Choose a 64 × 32 PNG up to 256 KiB')
  }
};

document.addEventListener("click", event => {
  const button = event.target.closest("button[data-do]");
  if (!button || button.disabled || sending) return;
  const key = button.dataset.do;
  const [action, arg] = key.split(":");
  editAction(action, arg, key);
});
$("pop").addEventListener("cancel", e => {
  if (sending) e.preventDefault()
});
document.addEventListener("keydown", e => {
  if (!e.target.matches("input") && !$("pop").open && (e.ctrlKey || e.metaKey) && e.key.toLowerCase() ===
    "z") {
    e.preventDefault();
    recall(editorCape(), e.shiftKey ? "redo" : "undo")
  }
});
window.addEventListener("resize", () => requestAnimationFrame(drawStage));
redraw();
