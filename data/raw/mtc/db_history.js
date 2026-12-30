/* The Single bus box, for routes as well as buses: type a route (56P) and see when its buses actually ran,
   the gaps riders waited at any stop, where they bunched, where they left the route, which stops MTC never
   recorded them at, and how fast they moved; type a bus (K0630) and the same history is added under its own
   record. Data: db/route/<KEY>.json and db/busx/<REG>.json, written hourly on our server by chennai_one
   v36/route_build.py from the live archive (MTC's own stop log and trip timetables, our GPS archive).
   Uses the page's helpers ($, esc, fmt, dlab, hourBars, BI, partial, showBus) and styles. */
'use strict';
(() => {
  const tick = () => Math.floor(Date.now() / 600000);
  const key = s => String(s || '').toUpperCase().replace(/[^A-Z0-9]/g, '');
  const T = t => { const d = new Date(t * 1000); return d.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Kolkata' }); };
  const D = t => { const d = new Date(t * 1000); return d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', timeZone: 'Asia/Kolkata' }); };
  const hm = m => m == null ? '' : `${String(Math.floor(((m % 1440) + 1440) % 1440 / 60)).padStart(2, '0')}:${String(((m % 60) + 60) % 60).padStart(2, '0')}`;
  const mins = s => { const m = /^(\d+):(\d+)$/.exec(s || ''); return m ? +m[1] * 60 + +m[2] : null; };
  const busA = r => `<a href="#bus=${esc(r)}" data-hbus="${esc(r)}"><b>${esc(r)}</b></a>`;
  const card = (title, body, sub) => `<div class="hist"><h3>${title}</h3>${sub ? `<p class="cap" style="margin:-4px 0 8px">${sub}</p>` : ''}${body}</div>`;
  const tbl = (head, rows, empty) => rows.length ? `<div class="scroll"><table>${head}${rows.join('')}</table></div>` : `<p class="cap">${empty}</p>`;

  const st = document.createElement('style');
  st.textContent = `
    .busq input { width: min(420px, 100%) !important; }
    .hist { margin-top: 18px; }
    .hist h3 { font-size: 15px; margin: 0 0 8px; }
    .hist td.gap-l { color: var(--amber); font-weight: 700; } .hist td.gap-b { color: var(--red); font-weight: 700; }
    .hist .row2 { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 8px; }
    .hist select { font: inherit; font-size: 13.5px; font-weight: 600; padding: 6px 9px; border-radius: 9px; border: 1px solid var(--hair); background: var(--raised); color: var(--ink); max-width: 100%; }
    .hist .chips a { display: inline-block; margin: 0 6px 6px 0; padding: 2px 8px; border-radius: 7px; border: 1px solid var(--hair); text-decoration: none; color: var(--ink); font-weight: 700; font-size: 12.5px; }
    .hist .chips a i { font-style: normal; color: var(--faint); font-weight: 500; margin-left: 4px; }
    #route-out[hidden], #bus-hist:empty { display: none; }`;
  document.head.append(st);

  const out = document.getElementById('bus-out');
  const rOut = document.createElement('div'); rOut.id = 'route-out'; rOut.hidden = true;
  out.after(rOut);
  const bHist = document.createElement('div'); bHist.id = 'bus-hist';
  out.append(bHist);
  document.getElementById('single-bus').addEventListener('click', e => {
    const a = e.target.closest('[data-hbus]'); if (a) { e.preventDefault(); window.showBus(a.dataset.hbus); return; }
    const r = e.target.closest('[data-hroute]'); if (r) { e.preventDefault(); showRoute(r.dataset.hroute); }
  });

  let RI = null;                                             // route index: key -> row
  const ri = fetch('route/index.json?t=' + tick()).then(r => r.ok ? r.json() : null).then(j => {
    RI = new Map(); for (const r of (j && j.routes) || []) RI.set(r[0], r); return RI; }).catch(() => (RI = new Map()));
  window.DBHistory = { hasRoute: q => !!(RI && RI.has(key(q))), ready: ri, showRoute };

  /* ---- a bus: its timings, bunching, dodging, strays and unrecorded stops, under its own record */
  const _showBus = window.showBus;
  window.showBus = function (reg) {
    rOut.hidden = true;
    _showBus(reg);
    const q = key(reg); bHist.innerHTML = '';
    if (!q) return;
    fetch(`busx/${q}.json?t=${tick()}`).then(r => r.ok ? r.json() : null).then(b => {
      if (!b || key($('bus-reg').value) !== q) return;
      const trips = b.trips || [];                         // [day, rno, dir, reg, start, from, act0, to, act1, n, of, skipped[], late, key]
      bHist.innerHTML = card(`Trips, as MTC recorded them <span class="cap">(last ${new Set(trips.map(t => t[0])).size} days)</span>`,
        tbl('<tr><th>Day</th><th>Route</th><th>Timetabled</th><th>Departed</th><th>Arrived</th><th class="n">Against MTC\'s timetable</th><th>Stops not recorded</th></tr>',
          trips.slice(0, 40).map(t => `<tr><td>${dlab(t[0])}</td><td><a href="#route=${esc(t[13])}" data-hroute="${esc(t[13])}"><span class="tag">${esc(t[1])}</span></a></td><td>${esc(t[4])}</td>`
            + `<td><b>${esc(t[6])}</b> ${esc(t[5])}</td><td><b>${esc(t[8])}</b> ${esc(t[7])}</td><td class="n">${t[12] == null ? '' : (t[12] > 0 ? '+' : '') + t[12] + ' min'}</td>`
            + `<td>${t[11].length ? `<b>${t[11].length}</b> of ${t[10]}: ${t[11].slice(0, 4).map(esc).join(', ')}${t[11].length > 4 ? '…' : ''}` : `<span class="cap">none (${t[9]} recorded)</span>`}</td></tr>`),
          'No trip of this bus in MTC\'s stop log for these days.'),
        'Departed / arrived: when MTC\'s tracking marked the first and last stop of the trip covered. Against MTC\'s timetable: the last recorded stop against the time MTC\'s timetable gives it for the trip MTC assigned; hours late usually means MTC kept the bus under an earlier trip\'s label, not that it ran hours late. Stops not recorded: stops on the trip\'s own list, between two it was recorded at, that MTC never marked — a detour, a GPS gap, or a stop not served; not proof the bus did not stop.')
        + histTables(b.bunch, b.dodge, b.stray, true);
    }).catch(() => {});
  };

  function histTables(bunch = [], dodge = [], stray = [], forBus) {
    return card(`Bunching <span class="cap">${bunch.length} case${bunch.length === 1 ? '' : 's'}</span>`,
        tbl(`<tr><th>When</th>${forBus ? '<th>Route</th>' : ''}<th>Near</th><th>Buses</th><th class="n">Closest</th></tr>`,
          bunch.slice(0, 40).map(c => `<tr><td>${D(c[0])} ${T(c[0])}${c[7] >= 120 ? `<br><span class="cap">together ${Math.round(c[7] / 60)} min</span>` : ''}</td>${forBus ? `<td><a href="#route=${esc(c[1])}" data-hroute="${esc(c[1])}"><span class="tag">${esc(c[1])}</span></a></td>` : ''}<td>${esc(c[3])}</td><td>${busA(c[4])} + ${busA(c[5])}</td><td class="n">${c[6]} m</td></tr>`),
          'No bunching measured.'),
        'Two buses of the same working, both moving, under 250 m apart along the route, away from the termini, on a working timetabled every 6 minutes or less often. One case per pair: the time they were first seen together, how long they stayed within 250 m, and their closest gap.')
      + card(`Route dodging <span class="cap">${dodge.length} time${dodge.length === 1 ? '' : 's'}</span>`,
        tbl(`<tr><th>When</th>${forBus ? '<th>Route</th>' : '<th>Bus</th>'}<th>Left the route near</th><th>Rejoined near</th><th class="n">Route skipped</th></tr>`,
          dodge.slice(0, 40).map(d => `<tr><td>${D(d[0])} ${T(d[0])}–${T(d[1])}</td><td>${forBus ? `<a href="#route=${esc(d[2])}" data-hroute="${esc(d[2])}"><span class="tag">${esc(d[2])}</span></a>` : busA(d[8])}</td><td>${esc(d[4])}</td><td>${esc(d[5])}</td><td class="n">${(d[6] / 1000).toFixed(1)} km<br><span class="cap">up to ${d[7]} m off</span></td></tr>`),
          'No bus seen leaving the route and rejoining it further on.'),
        'From our GPS archive: the bus went more than 150 m off its route line (at least once over 250 m) and came back further along, skipping 0.3–15 km of the route; not at a terminus. A road closure or a diversion looks the same: the motive is not known.')
      + (stray.length ? card(`Listed on a route it was not running <span class="cap">${stray.length}</span>`,
        tbl(`<tr><th>From</th><th>MTC's route</th>${forBus ? '' : '<th>Bus</th>'}<th class="n">Away from it</th><th class="n">For</th></tr>`,
          stray.slice(0, 30).map(s => `<tr><td>${D(s[0])} ${T(s[0])}</td><td><span class="tag">${esc(s[2])}</span></td>${forBus ? '' : `<td>${busA(s[3])}</td>`}<td class="n">${s[4] ?? ''} km</td><td class="n">${s[5] ? Math.round(s[5] / 60) + ' min' : 'ongoing'}</td></tr>`), ''),
        'MTC\'s own tracking listed the bus under this route while it was more than 2 km from every stop of it, with the trip under way.') : '');
  }

  /* where a route's buses leave it, grouped: a detour most trips take is the road in use (our route line or
     MTC's path is off there), not dodging; detect_dodges.py calls the same thing `usual` */
  function dodgePlaces(j, trips) {
    const g = new Map();
    for (const d of j.dodge || []) { const k = d[4] + ' → ' + d[5]; const x = g.get(k) || { n: 0, buses: new Set(), km: d[6] }; x.n++; x.buses.add(d[8]); g.set(k, x); }
    if (!g.size) return '';
    const rows = [...g.entries()].sort((a, b) => b[1].n - a[1].n).slice(0, 10);
    return card('Where buses leave the route', tbl('<tr><th>Left near → rejoined near</th><th class="n">Times</th><th class="n">Buses</th><th></th></tr>',
      rows.map(([k, x]) => `<tr><td>${esc(k)} <span class="cap">${(x.km / 1000).toFixed(1)} km of route</span></td><td class="n"><b>${x.n}</b></td><td class="n">${x.buses.size}</td><td>${trips && x.n >= trips / 2 ? '<span class="cap">most trips go this way: likely the road buses use, so our route line is off here, not a dodge</span>' : ''}</td></tr>`), ''),
      `Each stretch where buses left this route and rejoined it, over ${(j.days || []).length} days (${fmt(trips)} trips recorded). The full list is under Route dodging below${j.dodge.length >= 200 ? ' (latest 200)' : ''}.`);
  }

  /* ---- a route: everything the archive has on it */
  let R = null;
  function showRoute(q) {
    const k = key(q); if (!k) return;
    $('bus-reg').value = q; $('bus-hint').textContent = 'loading…';
    fetch(`route/${k}.json?t=${tick()}`).then(r => { if (!r.ok) throw new Error(r.status); return r.json(); }).then(j => {
      R = j; $('bus-hint').textContent = '';
      history.replaceState(null, '', '#route=' + k);
      out.hidden = true; rOut.hidden = false;
      drawRoute();
      document.getElementById('single-bus').scrollIntoView({ behavior: 'smooth' });
    }).catch(() => { $('bus-hint').textContent = `No history for route ${q} in the archive.`; });
  }

  function drawRoute() {
    const j = R, days = j.days || [], full = days.filter(d => !partial.has(d[0]));
    const avg = i => full.length ? full.reduce((a, d) => a + d[i], 0) / full.length : null;
    const tot = i => days.reduce((a, d) => a + d[i], 0);
    const det = Object.keys(j.detail || {}).sort().reverse();
    rOut.innerHTML = `<div class="kpis" style="margin-top:4px">${[
      [`<span class="tag" style="font-size:20px;padding:2px 9px">${esc(j.sn)}</span>`, j.ends ? `${esc(j.ends[0])} – ${esc(j.ends[1])}` : 'route'],
      [avg(1) == null ? '—' : fmt(avg(1)), `trips a day MTC recorded${j.freq ? ` · timetable ${esc(j.freq)}` : ''}`],
      [fmt(j.buses.length), `buses ran it in ${days.length} days`],
      [fmt(tot(3)), 'bunching cases'], [fmt(tot(4)), 'times a bus left the route'],
      [fmt(tot(6)), 'stops not recorded on trips']].map(([v, s]) => `<div class="kpi"><b>${v}</b><span>${s}</span></div>`).join('')}</div>`
      + card('Timings', det.length ? `<div class="row2"><select id="rt-day">${det.map(d => `<option value="${d}">${dlab(d)}${partial.has(d) ? ' (so far)' : ''}</option>`).join('')}</select>`
        + `<select id="rt-dir"></select><select id="rt-stop"></select></div><div id="rt-tim"></div>` : '<p class="cap">No trips of this route in MTC\'s stop log yet.</p>',
        'From MTC\'s own stop log: the time its tracking marked each stop covered by each trip. Pick a stop to see when every bus reached it and how long riders there waited between buses. <b style="color:var(--red)">red</b>: two buses within 3 minutes; <b style="color:var(--amber)">amber</b>: a wait of 20 minutes or more.')
      + card('Day by day', tbl('<tr><th>Day</th><th class="n">Trips</th><th class="n">Buses</th><th class="n">Bunching</th><th class="n">Left the route</th><th class="n">Listed while elsewhere</th><th class="n">Stops not recorded</th></tr>',
        days.slice().reverse().map(d => `<tr${partial.has(d[0]) ? ' class="part"' : ''}><td>${dlab(d[0])}${partial.has(d[0]) ? ' (so far)' : ''}</td>${d.slice(1, 7).map(v => `<td class="n">${fmt(v)}</td>`).join('')}</tr>`), ''))
      + dodgePlaces(j, tot(1))
      + histTables(j.bunch, j.dodge, j.stray, false)
      + (j.skipped && j.skipped.length ? card('Stops most often not recorded', tbl('<tr><th>Stop</th><th class="n">Trips</th></tr>', j.skipped.slice(0, 15).map(s => `<tr><td>${esc(s[0])}</td><td class="n">${s[1]}</td></tr>`), ''),
        'Stops on the trip\'s list, between two stops it was recorded at, that MTC never marked covered. A stop that tops this list on most trips may be one buses do not serve, or one MTC places off the road.') : '')
      + card('Speed by hour', '<svg class="chart" id="c-rt-speed"></svg>', 'Distance along the route between two GPS fixes of a bus over the time between them, all days, stops and traffic included.')
      + card(`Buses that ran it <span class="cap">${j.buses.length}</span>`, `<div class="chips">${j.buses.slice(0, 80).map(([r, n]) => `<a href="#bus=${esc(r)}" data-hbus="${esc(r)}">${esc(r)}<i>${n} trip${n === 1 ? '' : 's'}</i></a>`).join('')}</div>`);
    hourBars($('c-rt-speed'), [{ vals: j.speed, color: css('--red'), label: 'km/h' }], { unit: 'km/h', W: 720, h: 200 });
    if (!det.length) return;
    const dayS = $('rt-day'), dirS = $('rt-dir'), stopS = $('rt-stop');
    const setDay = () => {
      const dd = j.detail[dayS.value]; const dirs = dd.dirs;
      dirS.innerHTML = dirs.map((d, i) => `<option value="${i}">${esc(d.rno)}: ${esc(d.names[0])} → ${esc(d.names[d.names.length - 1])} (${d.trips.length} trips)</option>`).join('');
      setDir();
    };
    const setDir = () => {
      const d = j.detail[dayS.value].dirs[+dirS.value]; if (!d) return;
      const cnt = d.names.map((_, i) => d.trips.filter(t => t[2][i] != null).length);
      stopS.innerHTML = `<option value="-1">All trips: departures and arrivals</option>` + d.names.map((n, i) => `<option value="${i}">At stop ${i + 1}: ${esc(n)} (${cnt[i]} buses)</option>`).join('');
      draw();
    };
    const draw = () => {
      const d = j.detail[dayS.value].dirs[+dirS.value]; const si = +stopS.value; const el = $('rt-tim');
      const gapCell = g => g == null ? '<td class="n"></td>' : `<td class="n ${g <= 3 ? 'gap-b' : g >= 20 ? 'gap-l' : ''}">${g} min</td>`;
      if (si < 0) {
        let prev = null;
        const rows = d.trips.map(t => {
          const i0 = t[2].findIndex(m => m != null), i1 = t[2].length - 1 - t[2].slice().reverse().findIndex(m => m != null);
          const a0 = t[2][i0], g = prev == null || a0 == null || i0 > 2 ? null : a0 - prev; if (i0 <= 2 && a0 != null) prev = a0;
          return `<tr><td>${busA(t[0])}</td><td>${esc(t[1])}</td><td><b>${hm(a0)}</b> ${esc(d.names[i0])}</td><td><b>${hm(t[2][i1])}</b> ${esc(d.names[i1])}</td>${gapCell(g)}<td class="n">${t[3] || ''}</td></tr>`;
        });
        el.innerHTML = tbl('<tr><th>Bus</th><th>Timetabled</th><th>Departed</th><th>Arrived</th><th class="n">After the bus before</th><th class="n">Stops not recorded</th></tr>', rows, 'No trips.')
          + '<p class="cap">"After the bus before": minutes between departures from the start (trips first recorded within the first three stops).</p>';
      } else {
        const ts = d.trips.map(t => [t[2][si], t[0], t[1]]).filter(x => x[0] != null).sort((a, b) => a[0] - b[0]);
        const gaps = ts.slice(1).map((x, i) => x[0] - ts[i][0]);
        const longest = gaps.length ? Math.max(...gaps) : null, li = gaps.indexOf(longest), pairs = gaps.filter(g => g <= 3).length;
        el.innerHTML = `<p class="cap" style="font-size:13px;color:var(--soft)">${ts.length} buses reached <b>${esc(d.names[si])}</b>${longest != null ? `; the longest wait was <b>${longest} min</b> (${hm(ts[li][0])} to ${hm(ts[li + 1][0])})` : ''}${pairs ? `; <b style="color:var(--red)">${pairs} time${pairs === 1 ? '' : 's'}</b> a bus came within 3 min of the one before` : ''}.</p>`
          + tbl('<tr><th>Reached the stop</th><th>Bus</th><th>Trip timetabled</th><th class="n">Wait since the bus before</th></tr>',
            ts.map((x, i) => `<tr><td><b>${hm(x[0])}</b></td><td>${busA(x[1])}</td><td>${esc(x[2])}</td>${gapCell(i ? x[0] - ts[i - 1][0] : null)}</tr>`), 'No bus recorded at this stop.');
      }
    };
    dayS.onchange = setDay; dirS.onchange = setDir; stopS.onchange = draw;
    setDay();
  }

  // #route=56P opens a route, as #bus= opens a bus
  const h = location.hash.match(/route=([A-Za-z0-9]+)/);
  if (h) ri.then(() => showRoute(h[1]));
})();
