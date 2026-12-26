'use strict';

const $ = selector => document.querySelector(selector);
const design = new URLSearchParams(location.search).get('design') === '96' ? 96 : 224;
const expansion = design === 96;
const folder = expansion ? '/hardware/expansion96/' : '/hardware/';
const documentBase = expansion ? '/docs/BubbleForge96' : '/docs/BubbleForge';
document.title = design + ' cells · Wiring explorer · Bubble Forge';
$('#designs [data-design="' + design + '"]').setAttribute('aria-current', 'page');
$('#rackDiagram').hidden = !expansion;
if (expansion) $('#simulator').href = '/array#expansionStudy';
for (const link of document.querySelectorAll('[data-doc]')) link.href = documentBase + link.dataset.doc;
for (const link of document.querySelectorAll('[data-map]')) {
  link.href = folder + link.dataset.map;
  link.download = 'BubbleForge-' + design + '-' + link.dataset.map;
}
const parts = new Map(), nets = new Map(), tiles = new Map(), shells = new Map();
const families = new Map(), assumptions = new Map(), searchIndex = [];
const output = pin => pin.type === 'output' || pin.type === 'power_out';
const family = ref => ref.replace(/\d+$/, '');
const index = ref => Number(ref.slice(family(ref).length));
const format = n => n.toLocaleString('en-US');
const PIN_ROWS = 6;
let active, tile, cell = 1, bank = 1;
let cells, banks, perBank;

function link(pin) {
  const selection = tile?.shell === pin.reference ? {tile: tile.tile} : {ref: pin.reference};
  return '#' + new URLSearchParams({...selection, pin: pin.pin});
}

function append(parent, tag, attrs = {}, label) {
  const element = tag === 'svg' || parent instanceof SVGElement
    ? document.createElementNS('http://www.w3.org/2000/svg', tag)
    : document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) element.setAttribute(key, value);
  if (label !== undefined) element.textContent = label;
  return parent.appendChild(element);
}

// Generated CSV files have one record per line. Keep commas and doubled quotes in part values.
async function readMap(file, header, accept) {
  const response = await fetch(folder + file);
  if (!response.ok) throw new Error(file + ' unavailable');
  const lines = (await response.text()).trimEnd().split(/\r?\n/);
  if (lines.shift() !== header) throw new Error('Unexpected header in ' + file);
  const keys = header.split(',');
  for (const line of lines) {
    const fields = [...line.matchAll(/(?:^|,)(?:"((?:""|[^"])*)"|([^,]*))/g)]
      .map(m => m[2] ?? m[1].replaceAll('""', '"'));
    if (fields.length !== keys.length) throw new Error('Invalid row in ' + file);
    accept(Object.fromEntries(keys.map((key, i) => [key, fields[i]])));
  }
}

function collect(map, key, entry) {
  if (!map.has(key)) map.set(key, []);
  map.get(key).push(entry);
}

function register(kind, name, detail, extra = '') {
  const entry = {name, detail, href: '#' + new URLSearchParams({[kind]: name}),
    text: [name, detail, extra].join(' ').toUpperCase()};
  searchIndex.push(entry);
  return entry;
}

async function load() {
  await Promise.all([
    readMap('connections.csv', 'reference,model,value,pin,function,type,net', pin => {
      collect(parts, pin.reference, pin);
      collect(nets, pin.net, pin);
    }),
    readMap('tiles.csv', 'tile,shell,index,acoustic,positive,negative', tile => {
      tiles.set(tile.tile, tile);
      collect(shells, tile.shell, tile);
    }),
    readMap('BOM.csv', 'Item,Qty,References,Description,Footprint,Ports each,Model assumptions,Sourcing', row => {
      for (const ref of row.References.split(' ')) assumptions.set(ref, row['Model assumptions']);
    })
  ]);

  const natural = new Intl.Collator('en', {numeric: true});
  for (const ref of [...parts.keys()].sort(natural.compare)) {
    const [pin] = parts.get(ref);
    collect(families, family(ref), register('ref', ref, pin.value, pin.model + ' ' + assumptions.get(ref)));
  }
  // Each bank has a sequencer. All banks share one pooled PM1.
  cells = families.get('CELL')?.length;
  banks = families.get('SEQ')?.length;
  perBank = cells / banks;
  if (cells !== design || !Number.isInteger(perBank)) throw new Error('Inconsistent cell or bank count');
  $('#designInfo').textContent = banks + ' banks × ' + perBank + ' cells · ' +
    (expansion ? '30 mm source · 33.033 mm receiver' : '2 mm source · Live reference');
  for (const [name, pins] of nets) {
    pins.sort((a, b) => output(b) - output(a) || natural.compare(a.reference, b.reference));
    register('net', name, 'Net · ' + format(pins.length) + ' pins');
  }
  for (const tile of tiles.values()) register('tile', tile.tile, 'Tile · ' + tile.shell);

  $('#totals').textContent = [format(parts.size) + ' components', format(nets.size) + ' nets',
    format(tiles.size) + ' internal tiles'].join('  ·  ');
  $('#status').hidden = true;
  $('main').hidden = false;
  window.addEventListener('hashchange', inspect);
  new ResizeObserver(draw).observe($('#diagram'));
  inspect();
}

function renderList() {
  const list = $('#list');
  const query = $('#search').value.trim().toUpperCase();
  list.replaceChildren();
  list.scrollTop = 0;

  function row(entry) {
    const {href, name, detail} = entry;
    const item = append(list, 'a', {href, title: name + ' · ' + detail});
    append(item, 'b', {}, name);
    append(item, 'span', {}, detail);
    if (name === active.reference) item.setAttribute('aria-current', 'true');
  }

  if (!query) {
    const groups = {['Cell ' + cell]: [], ['Bank ' + bank]: [], System: []};
    for (const group of families.values()) {
      if (group.length === cells) groups['Cell ' + cell].push(group[cell - 1]);
      else if (group.length === banks) groups['Bank ' + bank].push(group[bank - 1]);
      else groups.System.push(...group);
    }
    for (const [label, entries] of Object.entries(groups)) {
      append(list, 'div', {class: 'label'}, label);
      entries.forEach(row);
    }
    const current = list.querySelector('[aria-current]');
    if (current) list.scrollTop = current.getBoundingClientRect().top - list.getBoundingClientRect().top - list.clientHeight / 2;
    return;
  }

  const exact = query.startsWith('=');
  const needle = exact ? query.slice(1) : query;
  const matches = [], prefixes = [], others = [];
  for (const item of searchIndex) {
    const name = item.name.toUpperCase();
    if (name === needle) matches.push(item);
    else if (!exact && name.startsWith(needle)) prefixes.push(item);
    else if (!exact && item.text.includes(needle)) others.push(item);
  }
  matches.push(...prefixes, ...others);
  append(list, 'div', {class: 'label'}, matches.length ? format(matches.length) + ' results' : 'No matches');
  let offset = 0;
  function more() {
    list.querySelector('button')?.remove();
    matches.slice(offset, offset + 60).forEach(row);
    offset += 60;
    if (offset < matches.length) append(list, 'button', {}, 'More results').onclick = more;
  }
  more();
}

function inspect() {
  const query = new URLSearchParams(location.hash.slice(1));
  tile = tiles.get(query.get('tile'));
  const source = nets.get(query.get('net'))?.[0];
  const target = source?.reference || tile?.shell || query.get('ref');
  const missing = (query.has('net') && !source) || (query.has('tile') && !tile) || (target && !parts.has(target));
  $('#status').hidden = !missing;
  if (missing) $('#status').textContent = 'Unknown reference. Showing the first chamber.';
  const ref = missing || !target ? 'CELL1' : target;
  const pins = parts.get(ref);
  active = pins.find(p => p === source || (!source && p.pin === query.get('pin'))) ||
    pins.find(p => p.net === tile?.acoustic) || pins.slice(0, PIN_ROWS).find(output) || pins[0];
  const group = families.get(family(ref));
  if (group.length === cells) {
    cell = index(ref);
    bank = Math.ceil(cell / perBank);
  } else if (group.length === banks) {
    bank = index(ref);
    cell = (bank - 1) * perBank + (cell - 1) % perBank + 1;
  }
  $('#reference').textContent = ref;
  $('#value').textContent = active.value;
  $('#assumption').textContent = assumptions.get(ref);
  const local = group.length === cells || group.length === banks;
  $('#model').textContent = active.model + (local ? ' / Bank ' + bank : ' / System');
  $('#jump').hidden = group.length === 1;
  const select = $('#instance');
  select.replaceChildren();
  for (const item of group) append(select, 'option', {value: item.name}, item.name);
  select.value = ref;
  select.onchange = () => { location.hash = new URLSearchParams({ref: select.value, pin: active.pin}); };

  showTiles(ref, pins);
  $('#net').textContent = active.net;
  $('#net').href = '#net=' + encodeURIComponent(active.net);
  $('#net').title = 'Inspect the driving pin';
  $('#filter').value = '';
  $('#filter').hidden = nets.get(active.net).length <= 6;
  $('#search').value = '';
  renderList();
  showTerminals();
  draw();
  if ($('article').getBoundingClientRect().top < 0) $('article').scrollIntoView({block: 'start'});
}

function showTiles(ref, pins) {
  const panel = $('#tiles');
  panel.hidden = !shells.has(ref);
  panel.replaceChildren();
  if (shells.has(ref)) {
    const items = shells.get(ref);
    const selected = tile || items[0];
    append(panel, 'span', {}, 'Internal shell tiles · ' + items.length);
    const selector = append(panel, 'select', {'aria-label': 'Internal tile'});
    for (const item of items) append(selector, 'option', {}, item.tile);
    selector.value = selected.tile;
    selector.onchange = () => { location.hash = 'tile=' + selector.value; };
    for (const role of ['acoustic', 'positive', 'negative']) {
      const pin = pins.find(p => p.net === selected[role]);
      append(panel, 'a', {href: '#tile=' + selected.tile + '&pin=' + pin.pin}, role + ' ' + pin.net);
    }
  }

}

function showTerminals() {
  const tbody = $('tbody');
  const query = $('#filter').value.trim().toUpperCase();
  const all = nets.get(active.net);
  const visible = all.filter(p => query.startsWith('=') ? p.reference === query.slice(1)
    : [p.reference, p.value, p.function, p.type].join(' ').toUpperCase().includes(query));
  $('#count').textContent = (query ? format(visible.length) + ' of ' : '') + format(all.length) + ' terminals';
  tbody.replaceChildren();
  for (const pin of visible) {
    const row = append(tbody, 'tr', {class: pin === active ? 'selected' : ''});
    const ref = append(append(row, 'td'), 'a', {href: link(pin)}, pin.reference);
    append(ref, 'span', {}, pin.value);
    for (const value of [pin.pin, pin.function, pin.type]) append(row, 'td', {}, value);
  }
  $('#terminals').scrollTop = 0;
}

// Show a complete neighborhood one bank channel page at a time. On narrow screens
// both directions share a single column and input arrows point back into the block.
function draw() {
  if (!active) return;
  const diagram = $('#diagram');
  const width = diagram.clientWidth;
  if (!width) return;
  const compact = width < 720;
  const pins = parts.get(active.reference);
  const groups = compact ? [pins] : [pins.filter(p => !output(p)), pins.filter(output)];
  const size = PIN_ROWS;
  const longest = groups.reduce((a, b) => a.length >= b.length ? a : b);
  const pages = Math.ceil(longest.length / size);
  const page = Math.floor(groups.find(g => g.includes(active)).indexOf(active) / size);
  const pager = $('#pages');
  pager.replaceChildren();
  if (pages > 1) {
    for (const dir of [-1, 1]) {
      const target = longest[(page + dir) * size];
      const button = append(pager, 'button', {'aria-label': dir < 0 ? 'Previous pins' : 'Next pins'}, dir < 0 ? '←' : '→');
      button.disabled = !target;
      button.onclick = () => { location.hash = link(target); };
      if (dir < 0) append(pager, 'span', {}, 'Pins · ' + (page + 1) + ' / ' + pages);
    }
  }

  const slices = groups.map(group => group.length <= size ? group : group.slice(page * size, (page + 1) * size));
  const height = 88 + Math.max(2, ...slices.map(group => group.length)) * 56;
  const pad = width < 440 ? 9 : 22;
  const left = compact ? pad : width / 2 - 113;
  const right = compact ? left + Math.min(138, Math.floor(width * .33)) : width / 2 + 113;
  const peerWidth = Math.min(170, Math.floor(width * (compact ? .28 : .17)));
  diagram.replaceChildren();
  const svg = append(diagram, 'svg', {viewBox: '0 0 ' + width + ' ' + height, 'aria-label': 'Pin diagram for ' + active.reference});
  append(svg, 'rect', {x: left, y: 20, width: right - left, height: height - 40, rx: 11, class: 'chip'});
  append(svg, 'text', {x: (left + right) / 2, y: 46, 'text-anchor': 'middle', 'font-weight': 700}, active.reference);
  for (const [side, group] of slices.entries()) {
    const sign = compact || side ? 1 : -1;
    const edge = sign === 1 ? right : left;
    const peerEdge = sign === 1 ? width - pad - peerWidth : pad + peerWidth;
    const wireWidth = Math.abs(peerEdge - edge);
    for (const [i, pin] of group.entries()) {
      const y = height / 2 + 20 + (i - (group.length - 1) / 2) * 56;
      const ends = nets.get(pin.net);
      const peer = ends.find(p => p !== pin);
      const color = pin.net.startsWith('M_') ? 'var(--mechanical)' :
        pin.type.startsWith('power') ? 'var(--power)' : 'var(--signal)';
      const target = append(svg, 'a', {href: link(pin), 'aria-label': 'Pin ' + pin.pin + ' · ' + pin.function + ' · ' + pin.net});
      append(target, 'title', {}, pin.net + ' · ' + format(ends.length) + ' terminals');
      const tag = pin.pin + ' ' + pin.function;
      const labelWidth = compact ? right - left - 8 : 108;
      append(target, 'rect', {x: sign === 1 ? edge - labelWidth : peerEdge + 2, y: y - 22,
        width: labelWidth + wireWidth - 2, height: 44, rx: 7, class: pin === active ? 'active' : 'wire'});
      append(target, 'text', {x: edge - sign * 10, y: y + 4, 'text-anchor': sign === 1 ? 'end' : 'start',
        'font-size': Math.min(13, (labelWidth - 16) / (.61 * tag.length))}, tag);
      append(target, 'line', {x1: edge, x2: peerEdge, y1: y + 6, y2: y + 6, stroke: color, 'stroke-width': 2});
      append(target, 'circle', {cx: edge, cy: y + 6, r: 4, fill: color});
      const tip = output(pin) ? peerEdge - 4 : edge + sign * 5;
      const dx = compact && !output(pin) ? 8 : -8;
      append(target, 'path', {d: 'M' + tip + ' ' + (y + 6) + 'l' + dx + ' -5v10z', fill: color});
      append(target, 'text', {x: (edge + peerEdge) / 2, y: y - 4, 'text-anchor': 'middle',
        style: 'fill:' + color, 'font-size': Math.min(13, (wireWidth - 8) / (.61 * pin.net.length))}, pin.net);

      const peerLink = append(svg, 'a', {href: link(peer)});
      append(peerLink, 'title', {}, peer.reference + ' · ' + peer.value + ' · pin ' + peer.pin);
      const x = peerEdge + sign * peerWidth / 2;
      append(peerLink, 'rect', {x: x - peerWidth / 2, y: y - 22, width: peerWidth, height: 44, rx: 7, class: 'peer'});
      append(peerLink, 'text', {x, y: y - 3, 'text-anchor': 'middle', 'font-weight': 650}, peer.reference);
      const more = output(pin) && ends.length > 2 ? ' +' + (ends.length - 2) : '';
      append(peerLink, 'text', {x, y: y + 13, 'text-anchor': 'middle', class: 'number'},
        (more && peerWidth < 95 ? '#' : 'Pin ') + peer.pin + more);
    }
  }
}

$('#search').oninput = renderList;
$('#filter').oninput = showTerminals;
$('form').onsubmit = event => {
  event.preventDefault();
  $('#list a')?.click();
};
$('#list').onclick = event => {
  const selected = event.target.closest('a');
  if (!selected) return;
  document.activeElement.blur();
  if (selected.hash === location.hash) inspect();
};
window.addEventListener('keydown', event => {
  if (event.key === '/' && !event.ctrlKey && !event.metaKey && !event.altKey &&
      !['INPUT', 'SELECT'].includes(event.target.tagName)) {
    event.preventDefault();
    $('#search').focus();
  }
});
load().catch(error => {
  $('#status').hidden = false;
  $('#status').textContent = 'Could not open the wiring map. ' + error.message;
});
