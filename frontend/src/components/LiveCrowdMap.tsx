import { useCallback, useEffect, useRef, useState } from 'react';
import { Crosshair, Layers, Maximize2, Minimize2, Minus, Plus, X } from 'lucide-react';
import type { FeatureCollection } from 'geojson';
import type { GeoJSONSource, Map as MapLibreMap, Popup } from 'maplibre-gl';
import 'maplibre-gl/dist/maplibre-gl.css';
import { loadBaseStyle } from '../map/baseStyle';
import { crowdColor, RANK_LABEL } from '../map/crowdColor';
import type { CrowdValue, MapLive, MapNetwork, PickedVehicle } from '../map/mapTypes';
import { addNetworkLayers, paintNetwork, styleForMode } from '../map/networkLayers';
import { VEHICLE_ZOOM, VehicleOverlay } from '../map/VehicleOverlay';
import { api } from '../services/api';
import type { CrowdLevel, TransportMode } from '../types/commutepulse';
import { CROWD_META, modeLabel } from './CrowdBadge';

const REFRESH_MS: Record<TransportMode, number> = { bus: 15_000, metro: 60_000, suburban_train: 60_000 };
const HOME_VIEW: Record<TransportMode, { center: [number, number]; zoom: number }> = {
  bus: { center: [80.215, 13.045], zoom: 11.1 },
  metro: { center: [80.235, 13.075], zoom: 11.6 },
  suburban_train: { center: [80.16, 13.03], zoom: 10.2 },
};
const NOUN: Record<TransportMode, string> = { bus: 'buses', metro: 'metro trains', suburban_train: 'trains' };
const LEVELS: CrowdLevel[] = ['low', 'moderate', 'high', 'very_high'];
const NO_COUNTS: Record<CrowdLevel, number> = { low: 0, moderate: 0, high: 0, very_high: 0 };

export interface MapFocus {
  lon: number;
  lat: number;
  zoom: number;
  me?: boolean;
}

interface LiveCrowdMapProps {
  mode: TransportMode;
  selectedRouteUid?: string | null;
  selectedServiceCode?: string | null;
  selectedRouteUids?: string[];
  selectedServiceCodes?: string[];
  /** Minutes from now that the colours are forecast for. Negative for earlier today. */
  horizon: number;
  /** Set when a rush hour is shown instead of now, for example "9 AM RUSH". */
  timeLabel: string | null;
  scenarioKey: string;
  /** Rain stations, police alerts and bunching spots, each with a `kind`, `color` and `text`. */
  extras: FeatureCollection;
  extrasControls: React.ReactNode;
  /** Set a new object to move the map there. */
  focus: MapFocus | null;
  onPickStop: (stop: { uid: string; name: string; lon: number; lat: number; crowd: CrowdValue | null }) => void;
  onOpenCoach: (vehicle: PickedVehicle) => void;
  onLocate: () => void;
}

function hasWebGl(): boolean {
  try {
    return Boolean(document.createElement('canvas').getContext('webgl2'));
  } catch {
    return false;
  }
}

const ROUND_BUTTON = 'grid h-11 w-11 place-items-center rounded-2xl bg-card text-ink shadow-md transition hover:bg-well';

/** Live map of one transport mode: glowing dots from afar, moving vehicles up close, coloured by crowd forecast. */
export function LiveCrowdMap({
  mode, selectedRouteUid, selectedServiceCode, selectedRouteUids, selectedServiceCodes, horizon, timeLabel, scenarioKey, extras, extrasControls, focus, onPickStop, onOpenCoach, onLocate,
}: LiveCrowdMapProps) {
  const frameRef = useRef<HTMLDivElement>(null);
  const mapBoxRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const mapRef = useRef<MapLibreMap | null>(null);
  const overlayRef = useRef<VehicleOverlay | null>(null);
  const networksRef = useRef<Record<string, MapNetwork>>({});
  const popupRef = useRef<Popup | null>(null);
  const pickStopRef = useRef(onPickStop);
  pickStopRef.current = onPickStop;

  const [ready, setReady] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [offline, setOffline] = useState(false);
  const [network, setNetwork] = useState<MapNetwork | null>(null);
  const [live, setLive] = useState<MapLive | null>(null);
  const [feedError, setFeedError] = useState(false);
  const [counts, setCounts] = useState(NO_COUNTS);
  const [zoom, setZoom] = useState(HOME_VIEW[mode].zoom);
  const [picked, setPicked] = useState<PickedVehicle | null>(null);
  const [hidden, setHidden] = useState<Set<CrowdLevel>>(new Set());
  const [showGlow, setShowGlow] = useState(true);
  const [showVehicles, setShowVehicles] = useState(true);
  const [showLines, setShowLines] = useState(true);
  const [showLayers, setShowLayers] = useState(false);
  const [full, setFull] = useState(false);

  // Rush hours have every crowd level, so they show how full each vehicle is. Other times compare vehicles.
  const compare = timeLabel === null;
  useEffect(() => setHidden(new Set()), [compare]);

  // The map library is large, so it is loaded only when this page opens.
  useEffect(() => {
    if (!hasWebGl()) {
      setProblem('This browser cannot show the live map. Please turn on hardware acceleration or use another browser.');
      return;
    }
    let active = true;
    void (async () => {
      const [lib, worker, base] = await Promise.all([
        import('maplibre-gl'), import('maplibre-gl/dist/maplibre-gl-worker.mjs?url'), loadBaseStyle(),
      ]);
      if (!active || !mapBoxRef.current || !canvasRef.current) return;
      lib.setWorkerUrl(worker.default);
      const map = new lib.Map({
        container: mapBoxRef.current, style: base.style, ...HOME_VIEW[mode], minZoom: 8.5, maxZoom: 18.5,
        maxBounds: [[79.2, 12.4], [81.0, 13.7]], dragRotate: false, pitchWithRotate: false, touchPitch: false, attributionControl: false,
      });
      map.touchZoomRotate.disableRotation();
      map.keyboard.disableRotation();
      map.addControl(new lib.AttributionControl({ compact: true, customAttribution: 'Data: reclaim.city' }), 'bottom-right');
      popupRef.current = new lib.Popup({ closeButton: false, offset: 10, maxWidth: '260px' });
      mapRef.current = map;
      setOffline(!base.online);
      map.on('zoom', () => setZoom(map.getZoom()));
      map.on('load', () => {
        if (!active || !canvasRef.current) return;
        addNetworkLayers(map, base.online);
        overlayRef.current = new VehicleOverlay(map, canvasRef.current);
        setReady(true);
      });
      map.on('click', (event) => {
        popupRef.current?.remove();
        const vehicle = overlayRef.current?.pick(event.point.x, event.point.y) ?? null;
        setPicked(vehicle);
        if (vehicle || !map.getLayer('cp-stops')) return;
        const { x, y } = event.point;
        const around: [[number, number], [number, number]] = [[x - 8, y - 8], [x + 8, y + 8]];
        const stop = map.queryRenderedFeatures(around, { layers: ['cp-stops'] })[0];
        if (stop && stop.geometry.type === 'Point') {
          const [lon, lat] = stop.geometry.coordinates;
          const { uid, name, pct, level } = stop.properties;
          pickStopRef.current({ uid: String(uid), name: String(name), lon, lat, crowd: pct == null ? null : { pct: Number(pct), level: level as CrowdLevel } });
          return;
        }
        const extra = map.queryRenderedFeatures(around, { layers: ['cp-extras'] })[0];
        if (extra) popupRef.current?.setLngLat(event.lngLat).setText(String(extra.properties.text)).addTo(map);
      });
      map.on('mousemove', (event) => {
        const over = overlayRef.current?.pick(event.point.x, event.point.y)
          || (map.getLayer('cp-stops') && map.queryRenderedFeatures(event.point, { layers: ['cp-stops', 'cp-extras'] }).length > 0);
        map.getCanvas().style.cursor = over ? 'pointer' : '';
      });
    })().catch(() => active && setProblem('The live map could not be loaded. Please refresh the page.'));
    return () => {
      active = false;
      overlayRef.current?.destroy();
      overlayRef.current = null;
      mapRef.current?.remove();
      mapRef.current = null;
      setReady(false);   // a new map must be styled and filled again
    };
    // The map is created once; later mode changes are handled below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Another mode: clear the old one at once, then draw the new network.
  useEffect(() => {
    if (!ready || !mapRef.current) return;
    let active = true;
    setPicked(null);
    setLive(null);
    setNetwork(null);
    setCounts(NO_COUNTS);
    setHidden(new Set());
    overlayRef.current?.clear();
    styleForMode(mapRef.current, mode);
    mapRef.current.easeTo({ ...HOME_VIEW[mode], duration: 700 });
    const networkKey = selectedRouteUids?.length
      ? `${mode}:${selectedRouteUids.join(',')}`
      : selectedRouteUid ? `${mode}:${selectedRouteUid}` : mode;
    const known = networksRef.current[networkKey];
    (known ? Promise.resolve(known) : api.getMapNetwork(mode, selectedRouteUid, selectedRouteUids))
      .then((res) => {
        if (active) setNetwork(res);
      })
      .catch(() => active && setFeedError(true));
    return () => {
      active = false;
    };
  }, [mode, ready, selectedRouteUid, selectedServiceCode, selectedRouteUids?.join(','), selectedServiceCodes?.join(',')]);

  // Moving vehicles, refreshed in the background. A failed refresh keeps what is on screen.
  useEffect(() => {
    if (!ready) return;
    let active = true;
    const refresh = async () => {
      if (document.hidden) return;
      try {
        const res = await api.getMapLive(
          mode,
          horizon,
          selectedRouteUid,
          selectedServiceCode,
          selectedRouteUids,
          selectedServiceCodes,
        );
        if (!active) return;
        overlayRef.current?.setServiceFilter(selectedRouteUid ?? null, selectedServiceCode ?? null);
        overlayRef.current?.setJourneyFilter(selectedRouteUids ?? [], selectedServiceCodes ?? []);
        overlayRef.current?.setLive(res);
        setLive(res);
        setFeedError(false);
      } catch {
        if (active) setFeedError(true);
      }
    };
    void refresh();
    const timer = window.setInterval(() => void refresh(), REFRESH_MS[mode]);
    const onVisible = () => void refresh();
    document.addEventListener('visibilitychange', onVisible);
    return () => {
      active = false;
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange', onVisible);
    };
  }, [mode, horizon, scenarioKey, ready, selectedRouteUid, selectedServiceCode, selectedRouteUids?.join(','), selectedServiceCodes?.join(',')]);

  useEffect(() => {
    overlayRef.current?.setOptions({ hidden, glow: showGlow, vehicles: showVehicles, selected: picked?.id ?? null, compare });
  }, [ready, hidden, showGlow, showVehicles, picked?.id, compare]);

  useEffect(() => {
    overlayRef.current?.setServiceFilter(selectedRouteUid ?? null, selectedServiceCode ?? null);
    overlayRef.current?.setJourneyFilter(selectedRouteUids ?? [], selectedServiceCodes ?? []);
  }, [ready, selectedRouteUid, selectedServiceCode, selectedRouteUids?.join(','), selectedServiceCodes?.join(',')]);

  useEffect(() => {
    if (!ready || !mapRef.current || network?.mode !== mode) return;
    paintNetwork(mapRef.current, network, live?.mode === mode ? live : null, overlayRef.current?.ranking ?? null);
  }, [ready, network, live, mode, compare]);

  // Counts and the open card follow the vehicles as they move from one crowd level to another.
  useEffect(() => {
    if (!ready) return;
    const tick = () => {
      const overlay = overlayRef.current;
      if (!overlay) return;
      setCounts(overlay.counts());
      setPicked((current) => (current ? overlay.details(current.id) : null));
    };
    tick();
    const timer = window.setInterval(tick, 2000);
    return () => window.clearInterval(timer);
  }, [ready, live, compare]);

  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return;
    const seen = (on: boolean) => (on ? 'visible' : 'none');
    for (const id of ['cp-line', 'cp-line-edge', 'cp-rail']) if (map.getLayer(id)) map.setLayoutProperty(id, 'visibility', seen(showLines));
    map.setLayoutProperty('cp-heat', 'visibility', seen(showGlow));
    map.setFilter('cp-line-picked', ['==', ['get', 'id'], picked?.mode === 'bus' ? (picked.routeUid ?? '') : '']);
  }, [ready, showLines, showGlow, picked?.mode, picked?.routeUid]);

  useEffect(() => {
    if (ready) (mapRef.current?.getSource('cp-extras') as GeoJSONSource | undefined)?.setData(extras);
  }, [ready, extras]);

  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map || !focus) return;
    map.flyTo({ center: [focus.lon, focus.lat], zoom: focus.zoom, duration: 1200 });
    if (focus.me) {
      (map.getSource('cp-me') as GeoJSONSource).setData({
        type: 'Feature', properties: {}, geometry: { type: 'Point', coordinates: [focus.lon, focus.lat] },
      });
    }
  }, [ready, focus]);

  useEffect(() => {
    const onChange = () => setFull(document.fullscreenElement === frameRef.current && frameRef.current !== null);
    document.addEventListener('fullscreenchange', onChange);
    return () => document.removeEventListener('fullscreenchange', onChange);
  }, []);

  const toggleFull = () => {
    // iPhones have no full-screen mode for a page part, so there the map simply covers the page.
    if (!document.fullscreenEnabled) {
      setFull((v) => !v);
      return;
    }
    const change = document.fullscreenElement ? document.exitFullscreen() : frameRef.current?.requestFullscreen();
    change?.catch(() => undefined);   // some phones do not allow it
  };

  const toggleLevel = useCallback((level: CrowdLevel) => {
    setHidden((prev) => {
      const next = new Set(prev);
      if (!next.delete(level)) next.add(level);
      return next;
    });
  }, []);

  const total = LEVELS.reduce((sum, level) => sum + counts[level], 0);
  const status = timeLabel ? timeLabel : horizon > 0 ? `+${horizon} MIN` : live?.tracking === 'gps' ? 'LIVE' : live?.tracking === 'timetable' ? 'TIMETABLE' : 'LAST KNOWN';
  const toggles: [string, boolean, (on: boolean) => void][] = [
    ['Crowd heat', showGlow, setShowGlow],
    [mode === 'bus' ? 'Buses' : 'Trains', showVehicles, setShowVehicles],
    ['Route lines', showLines, setShowLines],
  ];

  return (
    <div
      ref={frameRef}
      className={`isolate overflow-hidden bg-card ${full ? 'fixed inset-0 z-[1150] h-full w-full' : 'relative h-[64svh] min-h-[420px] rounded-3xl border border-line shadow-lg sm:h-[72vh] sm:min-h-[480px]'}`}
    >
      <div ref={mapBoxRef} role="application" aria-label={`Live ${modeLabel(mode)} crowd map`} className="h-full w-full" style={{ position: 'absolute', inset: 0 }} />
      <canvas ref={canvasRef} aria-hidden className="pointer-events-none absolute inset-0 h-full w-full" />

      {problem ? (
        <p className="absolute inset-0 grid place-items-center p-6 text-center text-sm text-ink-soft">{problem}</p>
      ) : (
        <>
          <div className="pointer-events-none absolute inset-x-16 top-3 flex flex-col items-center gap-2">
            <div role="status" className="flex items-center gap-2 whitespace-nowrap rounded-full bg-card px-4 py-2 text-sm shadow-md" title={live?.note}>
              <span className={`h-2.5 w-2.5 rounded-full ${live?.tracking === 'gps' ? 'animate-pulse bg-low' : live ? 'bg-sky-600' : 'bg-line'}`} />
              {live?.horizon_minutes === horizon ? (
                <>
                  <strong>{status}</strong>
                  <span className="text-ink-soft">{total.toLocaleString()} {NOUN[mode]}</span>
                </>
              ) : (
                <span className="text-ink-soft">{feedError ? 'Trying to reconnect...' : live ? 'Loading that forecast...' : `Finding ${NOUN[mode]}...`}</span>
              )}
            </div>
            {live?.note && (
              <div className="pointer-events-none max-w-[360px] rounded-full bg-card/95 px-3 py-1 text-[11.5px] text-ink-muted shadow-sm">
                {live.note}
              </div>
            )}
            {live && zoom < VEHICLE_ZOOM[mode] && (
              <p className="whitespace-nowrap rounded-full bg-night/85 px-3 py-1.5 text-[12px] font-semibold text-white shadow">
                Zoom in to see {NOUN[mode]} move
              </p>
            )}
            {offline && <p className="rounded-full bg-[#fdf3d3] px-3 py-1 text-[12px] text-moderate-ink">Street map is offline. Routes and vehicles still work.</p>}
          </div>

          <div className="absolute right-3 top-3 flex flex-col gap-2">
            <button type="button" aria-label={full ? 'Exit full screen' : 'Full screen'} onClick={toggleFull} className={ROUND_BUTTON}>
              {full ? <Minimize2 className="h-5 w-5" /> : <Maximize2 className="h-5 w-5" />}
            </button>
            <button type="button" aria-label="Zoom in" onClick={() => mapRef.current?.zoomIn()} className={ROUND_BUTTON}><Plus className="h-5 w-5" /></button>
            <button type="button" aria-label="Zoom out" onClick={() => mapRef.current?.zoomOut()} className={ROUND_BUTTON}><Minus className="h-5 w-5" /></button>
            <button type="button" aria-label="Show my location" onClick={onLocate} className={ROUND_BUTTON}><Crosshair className="h-5 w-5" /></button>
            <button
              type="button" aria-label="Map layers" aria-expanded={showLayers} onClick={() => setShowLayers((v) => !v)}
              className={`${ROUND_BUTTON} ${showLayers ? '!bg-sun' : ''}`}
            >
              <Layers className="h-5 w-5" />
            </button>
          </div>

          {showLayers && (
            <div className="absolute right-[4.25rem] top-3 z-10 w-56 space-y-1 rounded-2xl bg-card p-3 text-sm shadow-lg">
              {toggles.map(([label, on, set]) => (
                <label key={label} className="flex cursor-pointer items-center justify-between rounded-xl px-2 py-1.5 font-semibold hover:bg-well">
                  {label}
                  <input type="checkbox" checked={on} onChange={(e) => set(e.target.checked)} className="h-4 w-4 accent-moss" />
                </label>
              ))}
              {extrasControls}
            </div>
          )}

          <div className="absolute inset-x-3 bottom-[3.75rem] flex sm:bottom-10 flex-col items-center gap-2">
            {picked && (
              <div className="w-full max-w-md rounded-3xl bg-card p-4 shadow-xl">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <h2 className="text-lg font-bold">{picked.title}</h2>
                    <p className="text-[13px] text-ink-muted">{picked.detail}</p>
                  </div>
                  <button type="button" aria-label="Close" onClick={() => setPicked(null)} className="rounded-full bg-well p-1.5 text-ink-muted hover:text-ink">
                    <X className="h-4 w-4" />
                  </button>
                </div>
                <div className="mt-3 h-2.5 overflow-hidden rounded-full bg-well">
                  <div className="h-full rounded-full transition-all" style={{ width: `${Math.min(100, picked.pct)}%`, background: crowdColor((picked.rank ?? picked).pct) }} />
                </div>
                <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-[13px]">
                  <span><strong>{CROWD_META[picked.level].label}</strong> · about {picked.pct}% full (forecast)
                    {picked.rank && <span className="block text-ink-muted">{RANK_LABEL[picked.rank.level]} {picked.rank.level === 'moderate' ? 'for' : 'than most'} {NOUN[mode]} {horizon ? 'at that time' : 'right now'}</span>}
                  </span>
                  <span className="text-ink-muted">
                    {picked.next ? `Next: ${picked.next}` : picked.seenAt ? `GPS ${new Date(picked.seenAt).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}` : ''}
                  </span>
                </div>
                {picked.routeUid && (
                  <button type="button" onClick={() => onOpenCoach(picked)} className="mt-3 w-full rounded-2xl bg-sun px-4 py-2.5 text-[13px] font-bold text-ink hover:bg-sun-deep">
                    Open Coach X-Ray
                  </button>
                )}
              </div>
            )}
            <div className="flex max-w-full flex-wrap items-center justify-center gap-1 rounded-2xl bg-card p-1.5 shadow-md">
              <div role="group" aria-label="Show or hide crowd levels" title={compare ? `Compared with other ${NOUN[mode]} right now` : undefined} className="flex flex-wrap justify-center gap-1">
              {LEVELS.filter((level) => !compare || RANK_LABEL[level]).map((level) => {
                const on = !hidden.has(level);
                return (
                  <button
                    key={level} type="button" aria-pressed={on} onClick={() => toggleLevel(level)}
                    className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-xl px-1.5 py-1.5 text-[12px] sm:px-2.5 sm:text-[12.5px] font-semibold transition hover:bg-well ${on ? '' : 'opacity-40'}`}
                  >
                    <i className="h-3 w-3 rounded-full" style={{ background: CROWD_META[level].color }} />
                    {compare ? RANK_LABEL[level] : CROWD_META[level].label} <span className="text-ink-muted">{counts[level].toLocaleString()}</span>
                  </button>
                );
              })}
              </div>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
