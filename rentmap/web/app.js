const STATUS = { new:['New','var(--unk)'], favorite:['★ Favorite','#af52de'], contacted:['Contacted','#007aff'], viewing:['Viewing booked','#00b8d4'],
                 viewed:['Viewed','#5856d6'], contract:['Contract','#ff2d92'], rejected:['Rejected','#1c1c1e'], taken:['Already rented','#8e8e93'] };
const statusColor = r => (r.status && r.status !== 'new' && STATUS[r.status]) ? STATUS[r.status][1] : color(r);
const OUT = ['rejected', 'taken'];                         // listings that are out of the running
const $ = id => document.getElementById(id);
let sawRunning = false, rows = [], markers = {}, selected = null, settings = {}, pollTimer = null, jobNext = 0, lastJobId = null;

const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const SYMBOL = { EUR:'€', USD:'$', GBP:'£', JPY:'¥', CNY:'¥', KRW:'₩', INR:'₹', RUB:'₽', UAH:'₴', TRY:'₺', ILS:'₪', VND:'₫', THB:'฿' };
const sym = c => SYMBOL[c] || c || '€';
const lim = () => (settings.detected && settings.detected.limits) || { code:'EUR', low:800, high:1000, slider_max:2500 };
const num = n => Math.round(n).toLocaleString('en-US').replace(/,/g, ' ');
const money = (n, c) => ['$','£','¥','₩','₹'].includes(sym(c)) ? sym(c) + num(n) : num(n) + ' ' + sym(c);
const color = r => r.total == null ? 'var(--unk)' : r.total <= lim().low ? 'var(--cheap)' : r.total <= lim().high ? 'var(--mid)' : 'var(--high)';
const priceLabel = r => r.total == null ? '? ' + sym(r.currency) : money(r.total, r.currency) + (r.total_partial ? '+' : '');
const isNew = r => (Date.now() - new Date(r.first_seen)) < 36 * 3600 * 1000;

async function api(method, url, body) {
  const r = await fetch(url, { method, headers: body ? {'Content-Type':'application/json'} : {}, body: body ? JSON.stringify(body) : undefined });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof data.detail === 'string' ? data.detail : (data.error || r.statusText));
  return data;
}
function toast(msg, ms = 3500) { const t = $('toast'); t.textContent = msg; t.hidden = false; clearTimeout(t._t); t._t = setTimeout(() => t.hidden = true, ms); }

function clearNotice() { const n = $('notice'); n.hidden = true; n.innerHTML = ''; clearTimeout(n._t); }
function notice(kind, title, text, actions = []) {
  const n = $('notice'); clearTimeout(n._t);
  n.className = 'notice ' + kind;
  n.innerHTML = `<div class="nt"><div class="nm"><b></b><span></span></div><button class="nx" aria-label="Close">✕</button></div>` + (actions.length ? '<div class="na"></div>' : '');
  n.querySelector('b').textContent = title; n.querySelector('span').textContent = text || '';
  n.querySelector('.nx').onclick = clearNotice;
  actions.forEach(([label, fn]) => { const b = document.createElement('button'); b.textContent = label; b.onclick = () => { clearNotice(); fn(); }; n.querySelector('.na').appendChild(b); });
  n.hidden = false; void n.offsetWidth; n.classList.add('shake'); n.scrollIntoView({ block: 'nearest' });
  if (kind === 'ok') n._t = setTimeout(clearNotice, 10000);
}
const openSettingsDialog = () => $('openSettings').click();

const map = L.map('map', { zoomControl: false }).setView([30, 10], 2);
const mobile = () => matchMedia('(max-width:800px)').matches;
const padL = () => mobile() ? [20, 20] : [430, 30];
const OSM = '© OpenStreetMap contributors', ESRI = 'Tiles © Esri';
const esri = (svc, opt = {}) => L.tileLayer(`https://server.arcgisonline.com/ArcGIS/rest/services/${svc}/MapServer/tile/{z}/{y}/{x}`, { maxZoom: 19, ...opt });
const BASEMAPS = {
  light:     { name: 'Light',     sw: '#eceae6', layers: () => [esri('Canvas/World_Light_Gray_Base', { maxNativeZoom: 16, attribution: ESRI }), esri('Canvas/World_Light_Gray_Reference', { maxNativeZoom: 16 })] },
  dark:      { name: 'Dark',      sw: '#26282b', layers: () => [esri('Canvas/World_Dark_Gray_Base', { maxNativeZoom: 16, attribution: ESRI }), esri('Canvas/World_Dark_Gray_Reference', { maxNativeZoom: 16 })] },
  standard:  { name: 'Standard',  sw: 'linear-gradient(135deg,#aad3df,#f2efe9 55%,#c8facc)', layers: () => [L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 19, attribution: OSM })] },
  satellite: { name: 'Satellite', sw: 'linear-gradient(135deg,#2f4a2a,#6b7a4a 50%,#3a5a7a)', layers: () => [esri('World_Imagery', { attribution: 'Imagery © Esri, Maxar, Earthstar Geographics' }), esri('Reference/World_Boundaries_and_Places')] },
  terrain:   { name: 'Terrain',   sw: 'linear-gradient(135deg,#d9e8c4,#e8d9b5 55%,#b9d3a0)', layers: () => [L.tileLayer('https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png', { maxZoom: 17, attribution: OSM + ', SRTM, © OpenTopoMap (CC-BY-SA)' })] },
};
const dark = matchMedia('(prefers-color-scheme: dark)');
let baseKey = localStorage.getItem('rentmap.basemap'), baseLayers = [];
const defaultBase = () => dark.matches ? 'dark' : 'light';
function setBase(key, persist) {
  if (!BASEMAPS[key]) key = defaultBase();
  baseLayers.forEach(l => l.remove());
  baseLayers = BASEMAPS[key].layers(); baseLayers.forEach(l => l.addTo(map).bringToBack());
  baseKey = key; if (persist) localStorage.setItem('rentmap.basemap', key);
  document.querySelectorAll('.mapsw .menu button').forEach(b => b.classList.toggle('on', b.dataset.k === key));
}
dark.addEventListener('change', () => { if (!localStorage.getItem('rentmap.basemap')) setBase(defaultBase(), false); });
const switcher = L.control({ position: 'topright' });
switcher.onAdd = () => {
  const d = L.DomUtil.create('div', 'mapsw');
  d.innerHTML = '<button class="glass" title="Map style" aria-label="Map style"><svg class="i" viewBox="0 0 24 24"><path d="M12 3 2 8l10 5 10-5z"/><path d="m2 13 10 5 10-5"/><path d="m2 17.5 10 5 10-5" opacity=".45"/></svg></button>' +
    '<div class="menu glass">' + Object.entries(BASEMAPS).map(([k, b]) => `<button data-k="${k}"><span class="sw" style="background:${b.sw}"></span>${b.name}<span class="ck">✓</span></button>`).join('') + '</div>';
  L.DomEvent.disableClickPropagation(d); L.DomEvent.disableScrollPropagation(d);
  d.querySelector(':scope > button').onclick = () => d.classList.toggle('open');
  d.querySelectorAll('.menu button').forEach(b => b.onclick = () => { setBase(b.dataset.k, true); d.classList.remove('open'); });
  map.on('click', () => d.classList.remove('open'));
  return d;
};
switcher.addTo(map); L.control.zoom({ position: 'topright' }).addTo(map);
setBase(baseKey, false);
const legend = L.control({ position: 'bottomright' });
const buildLegend = () => { const d = L.DomUtil.create('div', 'legend glass');
  const l = lim(), c = l.code;
  d.innerHTML = `<i style="background:var(--cheap)"></i>up to ${money(l.low, c)}<br><i style="background:var(--mid)"></i>${num(l.low)}–${money(l.high, c)}<br>` +
    `<i style="background:var(--high)"></i>over ${money(l.high, c)}<br>` + '<i style="background:var(--unk)"></i>price unknown<br>' +
    '<span class="dash">dashed</span> — approximate location' +
    '<div class="lgsep"></div>' + Object.entries(STATUS).filter(([k]) => k !== 'new').map(([k, [l, c]]) => `<i style="background:${c}"></i>${l.replace('★ ', '')}`).join('<br>'); return d; };
legend.onAdd = buildLegend; legend.addTo(map);

function visible(r) {
  const max = +$('max').value, st = $('status').value, q = $('q').value.trim().toLowerCase();
  if (r.total == null ? !$('unk').checked : r.total > max) return false;
  if (st === 'active' && OUT.includes(r.status)) return false;
  if (!['active','all'].includes(st) && r.status !== st) return false;
  if (q && !(`${r.address} ${r.type} ${r.note} ${r.price_text}`.toLowerCase().includes(q))) return false;
  return true;
}

const photoUrl = (r, n) => `/photos/${encodeURIComponent(r.post_id)}/${encodeURIComponent(n)}`;
function galleryHtml(r) {
  if (!r.photos || !r.photos.length) return r.photos_more ? `<p class="sub"><a href="${esc(r.url)}" target="_blank" rel="noopener">${r.photos_more} photos on Facebook ↗</a></p>` : '';
  return `<div class="gal">${r.photos.map((n, i) => `<img src="${photoUrl(r, n)}" data-i="${i}" loading="lazy" alt="Photo ${i + 1}">`).join('')}` +
    (r.photos_more ? `<a class="more" href="${esc(r.url)}" target="_blank" rel="noopener">+${r.photos_more} more on Facebook ↗</a>` : '') + '</div>';
}
let lb = { list: [], i: 0 };
function lbShow() { $('lbImg').src = lb.list[lb.i]; $('lbCount').textContent = `${lb.i + 1} / ${lb.list.length}`;
  $('lbPrev').hidden = $('lbNext').hidden = lb.list.length < 2; }
function openViewer(r, i) { lb = { list: r.photos.map(n => photoUrl(r, n)), i }; lbShow(); $('lb').hidden = false; }
const lbStep = d => { lb.i = (lb.i + d + lb.list.length) % lb.list.length; lbShow(); };
$('lbPrev').onclick = () => lbStep(-1); $('lbNext').onclick = () => lbStep(1); $('lbClose').onclick = () => $('lb').hidden = true;
$('lb').addEventListener('mousedown', e => { if (e.target === $('lb')) $('lb').hidden = true; });
document.addEventListener('keydown', e => { if ($('lb').hidden) return; if (e.key === 'ArrowLeft') lbStep(-1); if (e.key === 'ArrowRight') lbStep(1); if (e.key === 'Escape') $('lb').hidden = true; });

const fmtShort = iso => { const d = new Date(iso); return isNaN(d) ? iso : d.toLocaleString(undefined, { weekday:'short', day:'numeric', month:'short', hour:'2-digit', minute:'2-digit' }); };
const fmtDate = iso => { if (!iso) return ''; const d = new Date(iso); return isNaN(d) ? '' : d.toLocaleString(undefined, { day:'numeric', month:'short', year:'numeric', hour:'2-digit', minute:'2-digit' }); };

function panelHtml(r) {
  const gmaps = 'https://www.google.com/maps/search/?api=1&query=' + encodeURIComponent(r.address + ', ' + (settings.city || ''));
  const facts = [['Type', r.type], ...(r.total_partial ? [['Price', 'rent only — utilities are extra (amount not stated)']] : []), ['Available', r.available_from || 'not specified'], ['Posted', fmtDate(r.posted_at)], ['Found', fmtDate(r.first_seen)],
                 ['Location', r.lat == null ? 'not found on the map' : r.approx ? 'approximate' : 'exact address'],
                 ...(r.status !== 'new' && r.status_at ? [['Status set', fmtDate(r.status_at)]] : [])].filter(f => f[1]);
  return `<button class="icon pclose" id="pClose" aria-label="Close">✕</button>
    ${galleryHtml(r)}
    <h2 class="ptitle">${esc(r.address)}</h2>
    <div class="pprice" style="color:${color(r)}">${esc(r.price_text || priceLabel(r))}</div>
    <dl class="facts">${facts.map(f => `<dt>${f[0]}</dt><dd>${esc(f[1])}</dd>`).join('')}</dl>
    ${r.note ? `<p class="pnote">${esc(r.note)}</p>` : ''}
    <div class="btnrow"><a class="btnlink primary" href="${esc(r.url)}" target="_blank" rel="noopener">Open on Facebook ↗</a>
      <a class="btnlink" href="${esc(gmaps)}" target="_blank" rel="noopener">Google Maps ↗</a></div>
    <h3 class="psec">Status</h3>
    <div class="chips" id="pStatus"></div>
    <h3 class="psec">Viewing</h3>
    <div class="vrow"><input type="datetime-local" id="pViewing" aria-label="Date and time of the viewing"><button id="pViewClear" class="ghost">Clear</button></div>
    <h3 class="psec">My notes</h3>
    <textarea id="pComment" placeholder="Phone number, questions, impressions…"></textarea>`;
}
function paintStatus(r) {
  const box = $('pStatus'); if (!box) return;
  box.innerHTML = Object.entries(STATUS).map(([k, [label, col]]) =>
    `<button class="chip${r.status === k ? ' on' : ''}" data-s="${k}" style="--c:${col}" aria-pressed="${r.status === k}">${label}</button>`).join('');
  box.querySelectorAll('.chip').forEach(b => b.onclick = () => save(r.post_id, { status: b.dataset.s }));
}
function openPanel(id) {
  const r = rows.find(x => x.post_id === id); if (!r) return;
  const p = $('panel'); p.innerHTML = panelHtml(r); p.hidden = false; p.scrollTop = 0;
  document.body.classList.add('panel-open');
  paintStatus(r);
  $('pClose').onclick = closePanel;
  p.querySelectorAll('.gal img').forEach(im => im.onclick = () => openViewer(r, +im.dataset.i));
  const vi = $('pViewing'); vi.value = r.viewing_at || '';
  vi.onchange = () => {                              // booking a date moves an undecided listing to "Viewing booked"
    const patch = { viewing_at: vi.value };
    if (vi.value && ['new', 'favorite', 'contacted'].includes(r.status)) patch.status = 'viewing';
    save(id, patch);
  };
  $('pViewClear').onclick = () => { vi.value = ''; save(id, { viewing_at: '' }); };
  const ta = $('pComment'); ta.value = r.comment || '';
  let t = null;                                     // saved while you type; the panel is never redrawn, so nothing is lost
  const flush = () => { clearTimeout(t); if (ta.value !== (r.comment || '')) save(id, { comment: ta.value }); };
  ta.oninput = () => { clearTimeout(t); t = setTimeout(flush, 600); };
  ta.onblur = flush;
}
function closePanel() {
  selected = null; $('panel').hidden = true; document.body.classList.remove('panel-open');
  document.querySelectorAll('.item.active').forEach(n => n.classList.remove('active'));
  Object.values(markers).forEach(m => m.getElement()?.firstChild?.classList.remove('sel'));
}

async function save(id, patch) {
  const r = rows.find(x => x.post_id === id); if (!r) return;
  const prev = Object.fromEntries([...Object.keys(patch), 'status_at'].map(k => [k, r[k]]));
  Object.assign(r, patch);                           // show the change at once, undo it if the server refuses
  if ('status' in patch) r.status_at = new Date().toISOString().slice(0, 19);
  if ('status' in patch || 'viewing_at' in patch) { render(false); if (selected === id) { paintStatus(r); const v = $('pViewing'); if (v) v.value = r.viewing_at || ''; } }
  try { await api('POST', '/api/listings/' + encodeURIComponent(id), patch); }
  catch (e) { Object.assign(r, prev); render(false); if (selected === id) paintStatus(r); toast('Could not save: ' + e.message); }
}

function select(id, fly) {
  selected = id;
  Object.entries(markers).forEach(([k, m]) => m.getElement()?.firstChild?.classList.toggle('sel', k === id));
  document.querySelectorAll('.item').forEach(n => n.classList.toggle('active', n.dataset.id === id));
  const m = markers[id];
  if (m && fly) map.flyTo(m.getLatLng(), Math.max(map.getZoom(), 15), { duration: .5 });
  openPanel(id);
}
map.on('click', closePanel);

function render(fit) {
  $('maxv').textContent = money(+$('max').value, lim().code);
  Object.values(markers).forEach(m => m.remove()); markers = {};
  const vis = rows.filter(visible).sort((a, b) => (a.total ?? 1e12) - (b.total ?? 1e12));
  const list = $('list'); list.innerHTML = '';
  for (const r of vis) {
    if (r.lat != null) {
      const icon = L.divIcon({ className: 'pin', html: `<span class="${r.approx ? 'approx' : ''}${r.post_id === selected ? ' sel' : ''}${OUT.includes(r.status) ? ' out' : ''}" style="background:${statusColor(r)}">${r.status === 'favorite' ? '★ ' : ''}${priceLabel(r)}</span>` });
      markers[r.post_id] = L.marker([r.lat, r.lng], { icon }).addTo(map).on('click', () => select(r.post_id, false));
    }
    const d = document.createElement('div');
    d.className = 'item' + (OUT.includes(r.status) ? ' rejected' : '') + (r.post_id === selected ? ' active' : '');
    d.dataset.id = r.post_id; d.style.setProperty('--sc', r.status !== 'new' ? statusColor(r) : 'transparent');
    const badges = (isNew(r) && r.status === 'new' ? '<span class="badge new1">new</span>' : '') +
      (r.status !== 'new' ? `<span class="badge" style="background:color-mix(in srgb, ${STATUS[r.status]?.[1] || 'var(--unk)'} 24%, transparent)">${esc(STATUS[r.status]?.[0] || r.status)}</span>` : '') +
      (r.lat == null ? '<span class="badge noloc" title="The location could not be determined">no pin</span>' : '');
    d.innerHTML = (r.photos && r.photos.length ? `<img class="th" src="${photoUrl(r, r.photos[0])}" loading="lazy" alt="">` : '') +
      `<div class="body"><div class="top"><span>${esc(r.address)}${badges}</span><span class="price" style="color:${color(r)}">${priceLabel(r)}</span></div>
      <div class="meta">${esc(r.type || '')} · available: ${esc(r.available_from || '?')}${r.viewing_at ? ' · <b class="vw">viewing ' + esc(fmtShort(r.viewing_at)) + '</b>' : ''}${r.photos && r.photos.length > 1 ? ' · ' + r.photos.length + ' photos' : ''}</div></div>`;
    d.onclick = () => select(r.post_id, r.lat != null);
    list.appendChild(d);
  }
  if (!vis.length) list.innerHTML = `<div class="empty">${rows.length ? 'No listings match these filters.' : 'No listings yet.<br>Add your groups in Settings, log in, then pick a period above.'}</div>`;
  $('count').textContent = rows.length ? `Showing ${vis.length} of ${rows.length}` : 'Nothing here yet — add groups in Settings and press a period button.';
  if (fit && Object.keys(markers).length) map.fitBounds(L.featureGroup(Object.values(markers)).getBounds(), { paddingTopLeft: padL(), paddingBottomRight: [30, 30], maxZoom: 16 });
}
['max','status','unk','q'].forEach(id => $(id).addEventListener('input', () => render(false)));

async function loadListings(fit) { rows = await api('GET', '/api/listings'); render(fit); }

const FIELDS = ['city','country_code','languages','parser','llm_provider','llm_model','llm_base_url','llm_api_key','browser_channel','cdp_url','max_posts_per_group'];
function fillSettings() {
  FIELDS.forEach(k => { const el = $('s_' + k); if (el && k !== 'llm_api_key') el.value = settings[k] ?? ''; });
  $('s_headless').checked = !!settings.headless;
  $('s_llm_api_key').value = ''; $('s_llm_api_key').placeholder = settings.llm_api_key_set ? '•••• saved (leave empty to keep)' : '';
  const d = settings.detected || {};
  $('detectedHint').textContent = 'Recognised languages: ' + (d.languages || []).join(', ') + ' · currency: ' + (d.currency || '') + '. Use "auto", "all" or a list like "de,fr,en".';
  $('llmBox').hidden = $('s_parser').value !== 'llm';
}
function applySettingsToUi() {
  const L_ = lim(), sl = $('max');
  if (sl.dataset.cur !== L_.code) {                      // price scale follows the country's currency
    sl.min = Math.round(L_.low / 2); sl.max = L_.slider_max; sl.step = Math.max(1, Math.round(L_.low / 80));
    sl.value = Math.round(L_.high * 1.2); sl.dataset.cur = L_.code;
    const lg = document.querySelector('.legend'); if (lg) lg.innerHTML = buildLegend().innerHTML;
  }
  $('title').textContent = settings.city ? 'Rentals — ' + settings.city : 'Choose a city';
  document.title = settings.city ? 'Rentals — ' + settings.city : 'rentmap';
  const usingCdp = !!settings.cdp_url, on = settings.fb_logged_in || usingCdp;
  $('fbDot').className = 'dot ' + (on ? 'on' : 'off');
  $('fbText').textContent = usingCdp ? 'Facebook: your Chrome (CDP)' : settings.fb_logged_in ? 'Facebook: logged in' : 'Facebook: not logged in';
  $('loginBtn').hidden = on;
  $('fbCta').hidden = on; $('fbRow').hidden = !on; $('scrape').classList.toggle('needs-login', !on);
  if (settings.city_center && !rows.some(r => r.lat != null)) map.setView(settings.city_center, 12);
}
async function loadSettings() { settings = await api('GET', '/api/settings'); applySettingsToUi(); }

async function saveSettings() {
  const body = { headless: $('s_headless').checked };
  FIELDS.forEach(k => { const v = $('s_' + k).value; if (k !== 'llm_api_key' || v) body[k] = v; });
  const was = settings.city + '|' + settings.country_code;
  try { settings = await api('PUT', '/api/settings', body); } catch (e) { return toast('Error: ' + e.message); }
  $('modal').hidden = true; toast('Saved');
  if (settings.city + '|' + settings.country_code !== was) return cityChanged();
  applySettingsToUi(); render(false);
}

async function loadGroups() {
  const gs = await api('GET', '/api/groups'), ul = $('groupList'); ul.innerHTML = '';
  if (!gs.length) ul.innerHTML = '<li><span class="nm hint">No groups yet</span></li>';
  for (const g of gs) {
    const li = document.createElement('li');
    li.innerHTML = `<input type="checkbox" ${g.enabled ? 'checked' : ''} style="width:auto" title="Scrape this group">
      <span class="nm"><b>${esc(g.name || g.fb_id)}</b> <small>${esc(g.fb_id)}${g.last_scraped ? ' · ' + esc(g.last_scraped.replace('T',' ')) : ''}</small></span>
      <a href="${esc(g.url)}" target="_blank" rel="noopener">↗</a><button class="link" style="color:var(--bad)">remove</button>`;
    li.querySelector('input').onchange = e => api('PATCH', '/api/groups/' + g.id, { enabled: e.target.checked });
    li.querySelector('button').onclick = async () => { await api('DELETE', '/api/groups/' + g.id); loadGroups(); };
    ul.appendChild(li);
  }
}
async function addGroup() {
  $('gErr').textContent = '';
  try { await api('POST', '/api/groups', { url: $('gUrl').value, name: $('gName').value }); $('gUrl').value = $('gName').value = ''; loadGroups(); }
  catch (e) { $('gErr').textContent = e.message; }
}

$('openSettings').onclick = () => { fillSettings(); loadGroups(); $('modal').hidden = false; };
$('closeSettings').onclick = () => $('modal').hidden = true;
$('modal').addEventListener('mousedown', e => { if (e.target === $('modal')) $('modal').hidden = true; });
$('s_parser').onchange = () => $('llmBox').hidden = $('s_parser').value !== 'llm';
$('gAdd').onclick = addGroup;
$('gUrl').addEventListener('keydown', e => { if (e.key === 'Enter') addGroup(); });
$('saveSettings').onclick = saveSettings;

let cityTimer = null, citySeq = 0;
function openCity() {
  const first = !settings.city;
  $('cityTitle').textContent = first ? 'Welcome! Where are you looking?' : 'Change city';
  $('cityMsg').textContent = ''; $('cityRes').innerHTML = ''; $('cityQ').value = '';
  $('cityModal').hidden = false; setTimeout(() => $('cityQ').focus(), 50);
}
async function cityChanged() {
  await loadGroups(); await loadListings(false); applySettingsToUi();
  if (settings.city_center) map.flyTo(settings.city_center, 12, { duration: .8 });
}
async function pickPlace(p) {
  try { settings = await api('POST', '/api/geo/select', p); }
  catch (e) { $('cityMsg').textContent = e.message; return; }
  $('cityModal').hidden = true; await cityChanged();
  toast('Showing ' + settings.city + ' — click the title to change');
}
const placeLabel = p => [p.state, p.country].filter(Boolean).join(', ');
async function searchCity() {
  const q = $('cityQ').value.trim(), my = ++citySeq, ul = $('cityRes');
  if (q.length < 2) { ul.innerHTML = ''; $('cityMsg').textContent = ''; return; }
  $('cityMsg').textContent = 'Searching…';
  try {
    const res = await api('GET', '/api/geo/search?q=' + encodeURIComponent(q));
    if (my !== citySeq) return;
    ul.innerHTML = ''; $('cityMsg').textContent = res.length ? '' : 'No city found — try another spelling.';
    res.forEach((p, i) => { const li = document.createElement('li'); if (!i) li.className = 'hl';
      li.innerHTML = `<span>${esc(p.city)}</span><small>${esc(placeLabel(p))}</small>`; li.onclick = () => pickPlace(p); ul.appendChild(li); });
  } catch (e) { if (my === citySeq) $('cityMsg').textContent = e.message; }
}
$('cityQ').addEventListener('input', () => { clearTimeout(cityTimer); cityTimer = setTimeout(searchCity, 450); });
$('cityQ').addEventListener('keydown', e => { if (e.key === 'Enter') { const f = $('cityRes').querySelector('li'); if (f) f.click(); else { clearTimeout(cityTimer); searchCity(); } } });
$('useLoc').onclick = () => {
  const msg = $('cityMsg'); msg.textContent = 'Asking your browser for your location…';
  if (!navigator.geolocation) { msg.textContent = 'Your browser can’t share its location — search for your city instead.'; return; }
  navigator.geolocation.getCurrentPosition(async pos => {
    msg.textContent = 'Finding your city…';
    try {
      const p = await api('POST', '/api/geo/reverse', { lat: pos.coords.latitude, lng: pos.coords.longitude });
      if (p.city) pickPlace(p); else msg.textContent = 'Couldn’t tell which city you are in — search for it instead.';
    } catch (e) { msg.textContent = e.message; }
  }, () => { msg.textContent = 'Location is blocked or unavailable — search for your city instead.'; }, { timeout: 12000, maximumAge: 600000 });
};
$('title').onclick = openCity;
$('title').addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') openCity(); });
$('closeCity').onclick = () => $('cityModal').hidden = true;
$('cityModal').addEventListener('mousedown', e => { if (e.target === $('cityModal')) $('cityModal').hidden = true; });
document.addEventListener('keydown', e => { if (e.key !== 'Escape' || !$('lb').hidden) return;
  if (!$('cityModal').hidden || !$('modal').hidden) { $('cityModal').hidden = true; $('modal').hidden = true; } else closePanel(); });

async function startLogin() {
  clearNotice();
  try { await api('POST', '/api/fb/login'); $('modal').hidden = true; poll(true); notice('info', 'Opening the Facebook window…', 'Log in there (including any verification). The window closes by itself when you are in.'); }
  catch (e) { notice('error', 'Could not open the Facebook window', e.message); }
}
$('loginBtn').onclick = $('loginBtn2').onclick = $('loginBig').onclick = startLogin;
$('logoutBtn').onclick = async () => {
  if (!confirm('Delete the saved Facebook session from this computer?')) return;
  try { await api('POST', '/api/fb/logout'); await loadSettings(); toast('Session deleted'); } catch (e) { toast(e.message); }
};

$('reprocess').onclick = async () => {
  $('modal').hidden = true;
  try { await api('POST', '/api/reprocess', {}); poll(true); } catch (e) { notice('error', 'Could not start', e.message); }
};
async function startScrape(hours) {
  clearNotice();
  if (!settings.city) return openCity();
  if (!settings.fb_logged_in && !settings.cdp_url) {
    $('fbCta').classList.remove('shake'); void $('fbCta').offsetWidth; $('fbCta').classList.add('shake');
    return notice('warn', 'Log in to Facebook first', 'Use the blue button below, then press a period again.');
  }
  try {
    const gs = await api('GET', '/api/groups');
    if (!gs.some(g => g.enabled)) return notice('warn', 'Add a Facebook group first', 'Paste the link of a group you are a member of in Settings, then press a period again.', [['Open Settings', openSettingsDialog]]);
    await api('POST', '/api/scrape', { hours }); poll(true);
  } catch (e) { notice('error', 'Could not start', e.message); }
}
document.querySelectorAll('.periods button[data-h]').forEach(b => b.onclick = () => startScrape(+b.dataset.h));
$('customGo').onclick = () => { const h = +$('customH').value; if (h > 0) startScrape(h); else toast('Enter a number of hours'); };
$('stopBtn').onclick = () => api('POST', '/api/job/stop');

function setBusy(busy) {
  document.querySelectorAll('.periods button, #loginBtn, #loginBtn2, #loginBig, #reprocess').forEach(b => b.disabled = busy);
}
function report(j) {
  const label = { scrape: 'Scan', login: 'Facebook login', reprocess: 'Re-reading' }[j.kind] || 'Job';
  if (j.status === 'error') {
    const msg = ([...j.events].reverse().find(e => e.level === 'error') || {}).msg || 'Something went wrong.';
    const acts = [];
    if (/log in|logged in|session|expired/i.test(msg)) acts.push(['Log in to Facebook', startLogin]);
    if (/group|settings|city/i.test(msg)) acts.push(['Open Settings', openSettingsDialog]);
    notice('error', label + ' failed', msg, acts);
  } else if (j.kind === 'login') {
    if (j.stats.logged_in) notice('ok', 'Facebook connected', 'Now pick a period above to collect listings.');
    else notice('warn', 'Not logged in', 'The Facebook window was closed before the login finished. Press “Log in to Facebook” and try again.', [['Log in to Facebook', startLogin]]);
  } else if (j.kind === 'reprocess' && j.status === 'done') {
    notice('ok', 'Saved posts re-read', `${j.stats.added ?? 0} more rentals found, ${j.stats.updated ?? 0} listings improved.`);
  } else if (j.kind === 'scrape' && j.status === 'done') {
    const found = j.stats.found ?? 0;
    if (!found) notice('warn', 'No posts were found', 'Check that the group link is right and that you are a member, or try a longer period.', [['Open Settings', openSettingsDialog]]);
    else notice('ok', 'Scan finished', `${j.stats.added ?? 0} new and ${j.stats.updated ?? 0} updated listings from ${found} posts.`);
  }
}
async function poll(reset) {
  clearTimeout(pollTimer);
  if (reset) { jobNext = 0; lastJobId = null; $('joblog').innerHTML = ''; }
  let j;
  try { j = await api('GET', '/api/job?since=' + jobNext); } catch { pollTimer = setTimeout(poll, 3000); return; }
  if (j.status === 'idle') { setBusy(false); return; }
  if (j.id !== lastJobId) { lastJobId = j.id; jobNext = 0; $('joblog').innerHTML = ''; j = await api('GET', '/api/job?since=0'); }
  $('jobbox').hidden = false;
  $('jobTitle').textContent = ({ scrape:'Scraping', login:'Facebook login', reprocess:'Re-reading saved posts' }[j.kind] || j.kind) + ' — ' +
    ({ running:'running…', done:'done', error:'error', stopped:'stopped' }[j.status]);
  const log = $('joblog');
  for (const e of j.events) { const d = document.createElement('div'); d.className = e.level; d.textContent = `${e.t}  ${e.msg}`; log.appendChild(d); }
  if (j.events.length) log.scrollTop = log.scrollHeight;
  jobNext = j.next;
  const running = j.status === 'running';
  if (running) sawRunning = true;
  setBusy(running); $('stopBtn').hidden = !running;
  if (running) { pollTimer = setTimeout(poll, 1000); return; }
  await loadSettings(); await loadListings(true);
  if (sawRunning || j.age < 30) report(j);          // not for a job that finished long before this page was opened
  sawRunning = false;
}

(async () => { await loadSettings(); await loadListings(true); poll(true); if (!settings.city) openCity(); })();
