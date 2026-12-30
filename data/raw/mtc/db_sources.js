/* Where DBSearch (dbsearch.js) gets its routes and buses: one source per dashboard family. Each reads files the
   dashboards and maps already publish, only when someone starts typing, so pages load no heavier.

   DBSearch.city(o)  MTC-style maps (Chennai /mapsv2, /delhi, /mumbai, /bengaluru): a rewritten live/vehicles.json
                     (fmt 2: [reg, working code, lat, lon, bearing, fix epoch, flags, etas]), data/timings.json
                     (working code -> route number, frequency), data/route_stops.json (where each working goes; it
                     arrives after the rest and fills destinations in), the per-bus archive db/bus/index.json
                     ([reg, days, km, type, last day, likely base]) and the dashboard's data.json (bunching: worst
                     routes and the latest cases).
       o.map      the map's folder, relative to the page ('../')
       o.archive  per-bus index (optional)       o.bunch  the dashboard's data.json (optional)
       o.ids      'fleet' (MTC, BEST: K0677, 8505) or 'plate' (Delhi, BMTC: DL51EV3378)
       o.alias    reg -> other spellings it answers to (MTC's own site writes J0733 as "ABJ 0733")
       o.page     reg -> what opens the bus's own page (a function on the page, or a link); default the live map
       o.city     a name to put on its routes (only for merged sources)
       o.routePage sn -> what opens the route's own view on the page (the MTC /db route history)
   DBSearch.rtc(o)   the state-transport maps on the shared engine (apsrtc tgsrtc amts hr rjrtc tricity kerala upsrtc):
                     live/vehicles.json with named cols (veh = plate or fleet no., oprs = route/service number,
                     next = where it is heading), live/routelink.json where the map has one (TGSRTC: route and
                     ends by trip), and the ledger's db/buses.json (every registration seen, with its routes).
       o.map, o.page as above; o.ledger  buses.json (optional); o.routelink true to read it; o.next false where the
       next column is not a place name (Kerala: a stop id); o.fleetNo where buses go by fleet number, not plate
   DBSearch.merge([sources], o)  several cities in one bar (/gcc). */
'use strict';
(() => {
  const D = window.DBSearch; if (!D) return;
  const { norm, esc, fmt } = D;
  const tick = (m = 5) => Math.floor(Date.now() / (m * 60000));
  const J = u => u ? fetch(u + (u.includes('?') ? '&' : '?') + 't=' + tick()).then(r => r.ok ? r.json() : null).catch(() => null) : Promise.resolve(null);
  const ago = s => s == null ? '' : s < 90 ? 'GPS just now' : s < 3600 ? `GPS ${Math.round(s / 60)} min ago` : s < 86400 ? `GPS ${Math.round(s / 3600)} h ago` : 'GPS over a day old';
  const hm = t => { const d = new Date(t * 1000); return String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0'); };
  const day = d => { if (!d) return ''; const s = String(d).replace(/-/g, ''); return `${+s.slice(6, 8)} ${'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(' ')[+s.slice(4, 6) - 1]}`; };
  const tc = s => String(s || '').toLowerCase().replace(/(^|[\s(\/.-])([a-z])/g, (m, a, b) => a + b.toUpperCase())
    .replace(/\b(Ac|Ev|Brts|Ksrtc|Rtc|Bs|Jbs|Mgbs|Pnbs|Isbt|Dtc|Bt)\b/g, m => m.toUpperCase());
  const pageOf = (o, id) => o.page ? o.page(id) : null;

  /* MTC numbers carry variant tags ours don't ("113 CT2" is our 113CT): the map's own rule (mapsv2 live.js svcNo) */
  const svcNo = rno => { const t = String(rno).trim().split(/\s+/); let o = t[0];
    t.slice(1).forEach(x => { if (/^(CT|CUT)\d*$/i.test(x)) o += 'CT'; else if (!/^(R|RE|E|D|C)?\d*$/i.test(x)) o += x; });
    return o.toUpperCase().replace(/[^A-Z0-9]/g, ''); };

  D.city = o => ({
    placeholder: o.placeholder || (o.ids === 'plate' ? 'Route or licence plate, e.g. ' + (o.eg || '56P or DL51EV3378') : 'Route or fleet number, e.g. ' + (o.eg || '56P or K0677')),
    empty: o.empty,
    load(update) {
      const map = o.map || '../';
      return Promise.all([J(map + 'live/vehicles.json'), J(map + 'data/timings.json'), J(o.archive), J(o.bunch)]).then(([V, T, A, DB]) => {
        T = T || {};
        const snSet = new Set(Object.values(T).map(t => t.sn));
        const snOf = code => { const t = T[code] || T[String(code).split('~')[0]]; if (t) return t.sn;
          const raw = String(code).replace(/^c:/, ''); if (snSet.has(raw)) return raw;
          const s = svcNo(raw); return [s, s + 'CT', s.replace(/CT$/, '')].find(x => x && snSet.has(x)) || raw; };
        const routes = new Map(), buses = new Map();
        const route = sn => { let r = routes.get(sn); if (!r) routes.set(sn, r = { sn, buses: [], codes: [], notes: [], links: [] }); return r; };
        for (const [code, t] of Object.entries(T)) { const r = route(t.sn); r.codes.push(code); if (!r.top || t.trips > T[r.top].trips) r.top = code; }
        const tag = o.city ? ` <span class="dbs-f">${esc(o.city)}</span>` : '';
        const busOf = id => { let b = buses.get(id); if (!b) buses.set(id, b = { id, label: id, keys: [id, ...(o.alias ? o.alias(id) : [])], notes: [], links: [] });
          if (o.ids === 'plate') b.plate = id; else b.fleet = id; return b; };
        const now = (V && V.t) || Date.now() / 1000;
        for (const v of (V && V.v) || []) {
          const [reg, code, , , , t, fl = ''] = v, b = busOf(reg), sn = snOf(code), age = now - t;
          if (age > 3 * 3600) continue;   // the feed keeps buses for a while after they stop reporting
          Object.assign(b, { route: sn, code, age, live: true, fl });
          b.state = [ago(age), /p/.test(fl) ? 'in depot' : /g/.test(fl) ? 'off its route' : /u/.test(fl) ? 'waiting for its trip' : ''].filter(Boolean).join(' · ');
          b.chip = /p/.test(fl) ? 'depot' : /u/.test(fl) ? 'waiting' : age > 900 ? Math.round(age / 60) + ' min' : '';
          route(sn).buses.push(reg);
        }
        for (const a of (A && A.buses) || []) {
          const [reg, days, km, , last, home] = a, b = busOf(reg);
          b.archived = true;
          b.sub = `Seen on ${days} day${days === 1 ? '' : 's'}, ${fmt(km)} km observed${last ? `, last ${day(last)}` : ''}${home ? ` · likely base ${esc(tc(home))}` : ''}`;
        }
        const B = DB && DB.bunching;
        if (B) {
          (B.top_routes || []).forEach((r, i) => { const R = routes.get(r[0]); if (R) R.notes.push(`Bunching: <b>${r[5]}%</b> of moving pairs on ${esc(r[2])} were under ${(B.rule || {}).bunch_m || 250} m apart (no. ${i + 1} of the worst routes)`); });
          const seen = new Map();
          for (const c of B.recent || []) {   // [when, route, working, near, bus, bus, gap m]
            const R = routes.get(c[1]); const txt = `${esc(c[0])} near ${esc(c[3])}: <b>${esc(c[4])}</b> and <b>${esc(c[5])}</b> ${c[6]} m apart`;
            if (R && (seen.get(c[1]) || 0) < 3) { R.notes.push('Bunched ' + txt); seen.set(c[1], (seen.get(c[1]) || 0) + 1); }
            for (const id of [c[4], c[5]]) { const b = buses.get(id); if (b && b.notes.length < 3) b.notes.push(`Bunched on <b>${esc(c[1])}</b> ${txt}`); }
          }
        }
        for (const r of routes.values()) {
          const t = T[r.top];
          if (t) r.freq = t.first && t.first === t.last ? `one trip a day, ${t.first}` : (t.freq || '') + (t.freq && t.first ? ` (${t.first}–${t.last})` : '');
          if (r.top) r.links.push(['Route on the live map', `${map}?route=${encodeURIComponent(r.top)}`]);
          if (o.routePage) { r.page = o.routePage(r.sn); r.pageText = 'History'; }   // the dashboard's own route view, when it has one
          if (o.city) r.sub = tag.trim();
        }
        for (const b of buses.values()) {
          const p = pageOf(o, b.id);
          if (p && (b.archived || o.pageLive)) b.page = p;
          b.links.push([b.live ? 'On the live map' : 'Live map', `${map}?bus=${encodeURIComponent(b.id)}`]);
          if (o.city) b.sub = (b.sub ? b.sub + ' · ' : '') + esc(o.city);
        }
        const nLive = [...buses.values()].filter(b => b.live).length;
        const ix = { routes: [...routes.values()], buses: [...buses.values()],
          stamp: `${o.city ? esc(o.city) + ': ' : ''}${V ? `${fmt(nLive)} buses live, positions as of ${hm(V.t)}` : 'live positions not available'} · ${fmt(routes.size)} routes${A ? ` · ${fmt((A.buses || []).length)} buses in the archive` : ''}` };
        // where each working goes: a bigger file, so it fills in after the first results are up
        J(map + 'data/route_stops.json').then(RS => {
          if (!RS) return;
          const ends = c => { const d = RS[c] && RS[c].d && RS[c].d[0]; return d ? [d.o, d.e] : null; };
          for (const r of ix.routes) { const e = ends(r.top) || ends(r.codes[0]); if (e) r.sub = `${esc(e[0])} – ${esc(e[1])}${o.city ? tag : ''}`; }
          for (const b of ix.buses) if (b.code) { const e = ends(b.code); if (e) b.to = e[1]; }
          update(ix);
        });
        return ix;
      });
    },
  });

  D.rtc = o => ({
    placeholder: o.placeholder || `Route or ${o.fleetNo ? 'fleet number' : 'licence plate'}, e.g. ${o.eg || '219 or TG09Z0620'}`,
    empty: o.empty,
    load() {
      const map = o.map || '../';
      return Promise.all([J(map + 'live/vehicles.json'), o.routelink ? J(map + 'live/routelink.json') : null, J(o.ledger)]).then(([V, RL, L]) => {
        const C = (V && V.cols) || [], ci = n => C.indexOf(n), [iID, iV, iT, iTy, iDp, iR, iN] = ['id', 'veh', 't', 'type', 'depot', 'oprs', 'next'].map(ci);
        const routes = new Map(), buses = new Map();
        const route = sn => { let r = routes.get(sn); if (!r) routes.set(sn, r = { sn, buses: [], to: new Map(), dp: new Set(), ran: 0, notes: [], links: [] }); return r; };
        const rno = s => String(s || '').split('|')[0].trim();   // APSRTC services are "number|depot"
        const busOf = reg => { let b = buses.get(reg); if (!b) buses.set(reg, b = { id: reg, label: reg, keys: [reg], notes: [], links: [] }); return b; };
        const now = (V && V.t) || Date.now() / 1000;
        for (const v of (V && V.buses) || []) {
          const reg = String(v[iV] || v[iID]), age = now - v[iT]; if (age > 3 * 3600) continue;
          const b = busOf(reg), rl = RL && RL[v[iID]];
          if (String(v[iID]) !== reg && !/^\d+$/.test(String(v[iID])) && String(v[iID]).length < 14) b.keys.push(String(v[iID]));
          const sn = rno(v[iR]) || (rl ? rno(rl[0]) : '');
          const to = (o.next !== false && iN >= 0 && v[iN]) || (rl ? rl[4] : '');   // Kerala's next is a stop id, not a place
          Object.assign(b, { live: true, age, route: sn, to: tc(to), mapId: v[iID] });
          b.state = ago(age);
          const ty = tc(v[iTy]), dp = tc(v[iDp] || (rl ? rl[2] : ''));
          b.sub = [ty, dp && `depot ${dp}`, rl && rl[3] ? `from ${tc(rl[3])}` : ''].filter(Boolean).join(' · ');
          b.chip = age > 900 ? Math.round(age / 60) + ' min' : '';
          if (sn) { const r = route(sn); r.buses.push(reg); if (to) r.to.set(tc(to), (r.to.get(tc(to)) || 0) + 1); if (dp) r.dp.add(dp); }
        }
        const LB = L && L.b, LC = (L && L.cols) || [];
        if (LB) {
          const [jT, jD, jF, jL, jN, jR] = ['type', 'depot', 'first', 'last', 'days', 'routes'].map(n => LC.indexOf(n));
          for (const [reg, a] of Object.entries(LB)) {
            const b = busOf(reg), rs = [...new Set((a[jR] || []).map(rno))];
            b.archived = true;
            const ran = a[jN] ? `ran on ${a[jN]} day${a[jN] === 1 ? '' : 's'}, last ${day(a[jL])}` : 'never seen running';
            b.notes.push(`${b.live ? '' : [tc(a[jT]), a[jD] && 'depot ' + tc(a[jD])].filter(Boolean).join(' · ') + ' · '}${ran}${rs.length ? ` · routes ${rs.slice(0, 5).map(esc).join(', ')}` : ''}`);
            for (const sn of rs) if (sn) route(sn).ran++;
          }
        }
        for (const r of routes.values()) {
          const to = [...r.to.entries()].sort((a, b) => b[1] - a[1]).slice(0, 2).map(x => esc(x[0]));
          r.sub = [to.length ? 'to ' + to.join(' / ') : '', r.dp.size ? `depot ${[...r.dp].slice(0, 2).map(esc).join(', ')}` : ''].filter(Boolean).join(' · ');
          if (r.ran) r.notes.push(`${fmt(r.ran)} bus${r.ran === 1 ? '' : 'es'} ran it in the ledger's days`);
          r.links.push(['Live map', `${map}?q=${encodeURIComponent(r.sn)}`]);
        }
        for (const b of buses.values()) {
          const p = pageOf(o, b.id); if (p && (b.archived || !LB)) { b.page = p; b.pageText = o.pageText; }   // the ledger knows only what it has seen
          b.links.push([b.live ? 'On the live map' : 'Live map', `${map}?bus=${encodeURIComponent(b.id)}`]);
        }
        const nLive = [...buses.values()].filter(b => b.live).length;
        return { routes: [...routes.values()], buses: [...buses.values()],
          stamp: `${V ? `${fmt(nLive)} buses live, positions as of ${hm(V.t)}` : 'live positions not available'} · ${fmt(routes.size)} routes${LB ? ` · ${fmt(Object.keys(LB).length)} registrations in the ledger` : ''}` };
      });
    },
  });

  /* several sources in one bar; their stamps join, and each route keeps its own city label */
  D.merge = (srcs, o = {}) => ({
    placeholder: o.placeholder || srcs[0].placeholder, empty: o.empty,
    load(update) {
      const got = srcs.map(() => null);
      const join = () => ({ routes: got.flatMap(x => x ? x.routes : []), buses: got.flatMap(x => x ? x.buses : []),
        stamp: got.filter(Boolean).map(x => x.stamp).join('<br>') + (o.stamp ? '<br>' + o.stamp : '') });
      return Promise.all(srcs.map((s, i) => Promise.resolve(s.load(ix => { got[i] = ix; update(o.decorate ? o.decorate(join()) : join()); })).then(ix => { got[i] = ix; })))
        .then(() => o.decorate ? o.decorate(join()) : join());
    },
  });
})();
