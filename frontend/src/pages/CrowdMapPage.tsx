import { useEffect, useMemo, useState } from 'react';
import type { FeatureCollection } from 'geojson';
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  Bus,
  Clock,
  GitCompareArrows,
  Navigation,
  Search,
  Train,
  TrainFront,
  X,
} from 'lucide-react';
import { CrowdBadge, modeLabel } from '../components/CrowdBadge';
import { LiveCrowdMap, type MapFocus } from '../components/LiveCrowdMap';
import type { CrowdValue } from '../map/mapTypes';
import { RUSH_HOURS, minutesFromNow } from '../map/shownTime';
import { api } from '../services/api';
import type {
  CorridorComparisonResponse,
  ForecastGridResponse,
  HeatmapResponse,
  HorizonMinutes,
  ScenarioState,
  SelectedJourneyContext,
  StopItem,
  TransportMode,
  WeatherLiveResponse,
} from '../types/commutepulse';

interface CrowdMapPageProps {
  scenario: ScenarioState;
  journey?: SelectedJourneyContext;
  focusSelectedVehicle?: boolean;
  defaultShowWeather?: boolean;
  onInspectCoach: (routeUid: string, vehicleUid?: string | null, mode?: TransportMode) => void;
  onPlanFromStop: (stopName: string) => void;
}

const HORIZONS: HorizonMinutes[] = [0, 15, 30, 60, 120];

interface SelectedStopDrawerData {
  stop_uid: string;
  stop_name: string;
  route_uid: string;
  route_short_name: string;
  route_long_name: string;
  transport_mode: TransportMode;
  latitude: number;
  longitude: number;
  is_interchange?: boolean;
  predicted_crowd_pct: number | null;
  crowd_level: 'low' | 'moderate' | 'high' | 'very_high';
  prediction_timestamp: string;
  freshness_status: string;
  source: string;
  waiting_pax?: number;
  delay_sec?: number;
}

export function CrowdMapPage({
  scenario,
  journey,
  focusSelectedVehicle = false,
  defaultShowWeather = false,
  onInspectCoach,
  onPlanFromStop,
}: CrowdMapPageProps) {
  const initialMode: TransportMode =
    journey?.selectedOption?.transport_mode ??
    (journey?.travelMode === 'metro' || journey?.travelMode === 'suburban_train' || journey?.travelMode === 'bus'
      ? journey.travelMode
      : 'bus');

  const [activeMapMode, setActiveMapMode] = useState<TransportMode>(initialMode);
  const [horizon, setHorizon] = useState<HorizonMinutes>(0);
  const [rush, setRush] = useState<{ label: string; offset: number } | null>(null);

  // Extra markers, switched on in the map's layer panel
  const [showWeatherOverlay, setShowWeatherOverlay] = useState(defaultShowWeather);
  const [showTrafficIncidents, setShowTrafficIncidents] = useState(true);

  const [heatmap, setHeatmap] = useState<HeatmapResponse | null>(null);
  const [weather, setWeather] = useState<WeatherLiveResponse | null>(null);

  const [selectedStop, setSelectedStop] = useState<SelectedStopDrawerData | null>(null);
  const [forecastGrid, setForecastGrid] = useState<ForecastGridResponse | null>(null);
  const [departures, setDepartures] = useState<
    Array<{
      type: string;
      freshness_status: string;
      transport_mode: string;
      route_uid: string;
      route_short_name?: string;
      stop_name: string;
      predicted_arrival?: string;
      departure_time?: string;
      delay_seconds?: number | null;
    }>
  >([]);
  const [loadingDepartures, setLoadingDepartures] = useState(false);

  const [searchQuery, setSearchQuery] = useState('');
  const [searchResults, setSearchResults] = useState<StopItem[]>([]);
  const [focus, setFocus] = useState<MapFocus | null>(null);
  const [locateMessage, setLocateMessage] = useState<string | null>(null);

  const [showCompareDrawer, setShowCompareDrawer] = useState(false);
  const [comparison, setComparison] = useState<CorridorComparisonResponse | null>(null);
  const [loadingCompare, setLoadingCompare] = useState(false);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setShowWeatherOverlay(defaultShowWeather);
  }, [defaultShowWeather]);

  useEffect(() => {
    setHeatmap(null);
    setSelectedStop(null);
    setForecastGrid(null);
    setError(null);
  }, [journey?.origin, journey?.destination, journey?.selectedOption?.route_uid]);

  // Stop forecasts and weather for the drawer and the extra markers; the map loads its own vehicles.
  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    setSelectedStop(null);
    const journeyRouteUids = focusSelectedVehicle
      ? (journey?.selectedOption?.legs?.filter((leg) => leg.transport_mode === activeMapMode).map((leg) => leg.route_uid)
        ?? (journey?.selectedOption?.transport_mode === activeMapMode ? [journey.selectedOption.route_uid] : []))
      : [];
    Promise.all([api.getHeatmap(horizon, activeMapMode, journeyRouteUids), api.getWeather().catch(() => null)])
      .then(([hmRes, wxRes]) => {
        if (!active) return;
        setHeatmap(hmRes);
        if (wxRes) setWeather(wxRes);
      })
      .catch((err) => {
        if (active) setError(err instanceof Error ? err.message : 'Unable to load stop forecasts.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [
    activeMapMode,
    horizon,
    scenario.scenario,
    focusSelectedVehicle,
    journey?.origin,
    journey?.destination,
    journey?.selectedOption?.route_uid,
  ]);

  // Search stops/stations scoped to activeMapMode first
  useEffect(() => {
    const q = searchQuery.trim();
    if (q.length < 2) {
      setSearchResults([]);
      return;
    }
    const timer = window.setTimeout(() => {
      api
        .getStops({ q, mode: activeMapMode, limit: 8 })
        .then((res) => {
          if (res.stops.length > 0) {
            setSearchResults(res.stops);
          } else {
            api
              .getStops({ q, limit: 8 })
              .then((fallbackRes) => setSearchResults(fallbackRes.stops))
              .catch(() => setSearchResults([]));
          }
        })
        .catch(() => setSearchResults([]));
    }, 180);
    return () => window.clearTimeout(timer);
  }, [searchQuery, activeMapMode]);

  // Load departures & 2-hour crowd forecast whenever a stop is selected
  useEffect(() => {
    if (!selectedStop) {
      setForecastGrid(null);
      setDepartures([]);
      return;
    }
    let active = true;
    setLoadingDepartures(true);
    if (selectedStop.route_uid) {
      api
        .getForecastGrid({
          route_uid: selectedStop.route_uid,
          stop_id: selectedStop.stop_uid,
          mode: selectedStop.transport_mode,
        })
        .then((res) => {
          if (active) setForecastGrid(res);
        })
        .catch(() => {
          if (active) setForecastGrid(null);
        });
    } else {
      setForecastGrid(null);
    }

    api
      .getDepartures(selectedStop.stop_name, selectedStop.transport_mode)
      .then((res) => {
        if (active) setDepartures(res.departures);
      })
      .catch(() => {
        if (active) setDepartures([]);
      })
      .finally(() => {
        if (active) setLoadingDepartures(false);
      });

    return () => {
      active = false;
    };
  }, [selectedStop?.stop_uid, selectedStop?.stop_name, selectedStop?.route_uid, scenario.scenario]);

  const heatmapByStopUid = useMemo(() => {
    const map = new Map<string, (typeof heatmap extends null ? never : NonNullable<typeof heatmap>['stops'][number])>();
    for (const s of heatmap?.stops ?? []) {
      map.set(s.stop_uid, s);
      map.set(s.stop_name.toLowerCase(), s);
    }
    return map;
  }, [heatmap]);

  const extras = useMemo<FeatureCollection>(() => {
    const features: FeatureCollection['features'] = [];
    const add = (kind: string, lon: number | null | undefined, lat: number | null | undefined, color: string, text: string) => {
      if (lon != null && lat != null) features.push({ type: 'Feature', geometry: { type: 'Point', coordinates: [lon, lat] }, properties: { kind, color, text } });
    };
    if (showWeatherOverlay) {
      for (const st of weather?.chennai_stations ?? []) {
        const rain = Number(st.precip_mm || 0);
        add('weather', st.longitude, st.latitude, rain > 0.2 ? '#0284C7' : '#7DD3FC', `${st.name}: ${st.temp_c ?? '--'}°C, rain ${rain} mm`);
      }
    }
    if (showTrafficIncidents) {
      if (activeMapMode === 'bus') {
        for (const hs of heatmap?.bunching_hotspots ?? []) {
          add('bunching', hs.longitude, hs.latitude, '#A855F7', `Buses often bunch up at ${hs.stop_name}`);
        }
      }
      for (const inc of heatmap?.active_incidents ?? []) add('incident', inc.longitude, inc.latitude, '#F43F5E', `Traffic alert: ${inc.title}`);
    }
    return { type: 'FeatureCollection', features };
  }, [showWeatherOverlay, showTrafficIncidents, weather, heatmap, activeMapMode]);

  const openStop = (stop: { uid: string; name: string; lon: number; lat: number; mode: TransportMode; crowd?: CrowdValue | null }) => {
    const hm = heatmapByStopUid.get(stop.uid) ?? heatmapByStopUid.get(stop.name.toLowerCase());
    setSelectedStop({
      stop_uid: stop.uid,
      stop_name: stop.name,
      route_uid: hm?.route_uid || '',
      route_short_name: hm?.route_short_name || '',
      route_long_name: hm?.route_long_name || '',
      transport_mode: stop.mode,
      latitude: stop.lat,
      longitude: stop.lon,
      predicted_crowd_pct: stop.crowd ? stop.crowd.pct : hm ? hm.estimated_occupancy_pct : null,
      crowd_level: stop.crowd?.level ?? hm?.crowd_level ?? 'moderate',
      prediction_timestamp: hm?.last_updated || new Date().toISOString(),
      freshness_status: hm ? hm.freshness_status : 'HISTORICAL',
      source: heatmap?.source || '',
      waiting_pax: hm?.waiting_passengers_p,
      delay_sec: hm?.predicted_delay_seconds,
    });
  };

  const handleSelectSearchStop = (st: StopItem) => {
    if (st.transport_mode !== activeMapMode) setActiveMapMode(st.transport_mode);
    openStop({ uid: st.stop_uid, name: st.name, lon: st.longitude, lat: st.latitude, mode: st.transport_mode });
    setSearchQuery('');
    setSearchResults([]);
    // After a mode change the map first returns to that mode's own view.
    window.setTimeout(() => setFocus({ lon: st.longitude, lat: st.latitude, zoom: 15 }), st.transport_mode === activeMapMode ? 0 : 900);
  };

  const handleLocateMe = () => {
    if (!navigator.geolocation) {
      setLocateMessage('Location is not supported by this browser.');
      return;
    }
    setLocateMessage('Requesting location permission...');
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setLocateMessage(null);
        setFocus({ lon: pos.coords.longitude, lat: pos.coords.latitude, zoom: 15, me: true });
      },
      () => {
        setLocateMessage('Location permission denied. Showing full Chennai view.');
      },
      { timeout: 6000 },
    );
  };

  const handleOpenCompare = () => {
    const nextState = !showCompareDrawer;
    setShowCompareDrawer(nextState);
    if (nextState) {
      setLoadingCompare(true);
      api
        .compareCorridorModes(
          journey?.origin || 'Tambaram',
          journey?.destination || 'Guindy',
          journey?.departureTime || '08:30',
          horizon,
        )
        .then(setComparison)
        .catch(() => setComparison(null))
        .finally(() => setLoadingCompare(false));
    }
  };

  return (
    <section className="space-y-3.5">
      {/* Header + Top Mode Selector (BUS | METRO | SUBURBAN TRAIN) */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="cp-eyebrow">Chennai Live Transit Atlas</p>
          <h1 className="mt-1 text-3xl font-bold tracking-tight sm:text-4xl">Crowd Map</h1>
        </div>

        <div className="grid w-full grid-cols-[1fr_1fr_1.7fr] rounded-2xl border border-line bg-card p-1 sm:inline-flex sm:w-auto">
          {(
            [
              { id: 'bus', label: 'BUS', icon: Bus },
              { id: 'metro', label: 'METRO', icon: TrainFront },
              { id: 'suburban_train', label: 'SUBURBAN TRAIN', icon: Train },
            ] as const
          ).map((tab) => {
            const Icon = tab.icon;
            const active = activeMapMode === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => setActiveMapMode(tab.id)}
                className={`inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded-xl px-1.5 py-2.5 text-[12.5px] font-bold sm:px-3.5 sm:py-2 sm:text-[13px] sm:tracking-wide transition ${
                  active ? 'bg-sun text-ink shadow-sm' : 'text-ink-soft hover:text-ink'
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                <span>{tab.label}</span>
              </button>
            );
          })}
        </div>
      </div>

      {/* Search + Quick Actions Bar */}
      <div className="flex flex-col gap-2.5 sm:flex-row sm:items-center">
        <div className="relative flex-1">
          <div className="flex items-center gap-2 rounded-2xl border border-line bg-card px-3.5 py-2.5">
            <Search className="h-4 w-4 text-moss" />
            <input
              type="text"
              aria-label="Search stops or stations"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search a stop or station"
              className="w-full bg-transparent text-[13px] font-semibold text-ink placeholder:text-ink-muted focus:outline-none"
            />
            {searchQuery && (
              <button
                type="button"
                onClick={() => {
                  setSearchQuery('');
                  setSearchResults([]);
                }}
                className="text-ink-muted hover:text-ink"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            )}
          </div>
          {searchResults.length > 0 && (
            <div className="absolute left-0 right-0 top-11 z-30 rounded-2xl border border-line bg-card p-1.5 shadow-lg">
              {searchResults.map((st) => (
                <button
                  key={st.stop_uid}
                  type="button"
                  onClick={() => handleSelectSearchStop(st)}
                  className="flex w-full items-center justify-between rounded-xl px-3 py-2 text-left text-[13px] text-ink hover:bg-ink/8"
                >
                  <span className="font-bold">{st.name}</span>
                  <span className="text-[11.5px] text-moss">{modeLabel(st.transport_mode)}</span>
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div role="group" aria-label="Time shown on the map" className="flex w-full sm:w-auto rounded-2xl border border-line bg-card p-1">
            {[null, ...RUSH_HOURS].map((slot) => {
              const active = slot ? rush?.label === slot.label : !rush;
              return (
                <button
                  key={slot?.label ?? 'now'}
                  type="button"
                  aria-pressed={active}
                  onClick={() => setRush(slot && { label: slot.label, offset: minutesFromNow(slot.minute) })}
                  className={`flex-1 whitespace-nowrap rounded-xl px-3 py-2 text-[12.5px] sm:py-1.5 font-bold transition ${active ? 'bg-sun text-ink' : 'text-ink-muted hover:text-ink'}`}
                >
                  {slot?.label ?? (horizon ? `+${horizon} min` : 'Now')}
                </button>
              );
            })}
          </div>
          <button
            type="button"
            onClick={handleOpenCompare}
            className={`inline-flex w-full items-center justify-center gap-1.5 rounded-2xl border px-3 py-2.5 text-[12.5px] font-bold sm:w-auto sm:py-2 transition ${
              showCompareDrawer
                ? 'border-ink bg-sun text-ink'
                : 'border-moss/40 bg-sage text-moss hover:bg-sage'
            }`}
          >
            <GitCompareArrows className="h-3.5 w-3.5" /> Compare Modes
          </button>
        </div>
      </div>

      {locateMessage && (
        <div className="rounded-xl border border-line bg-card px-3 py-1.5 text-[12.5px] text-ink-soft">
          {locateMessage}
        </div>
      )}

      <LiveCrowdMap
        mode={activeMapMode}
        selectedRouteUids={
          focusSelectedVehicle
            ? (journey?.selectedOption?.legs?.filter((leg) => leg.transport_mode === activeMapMode).map((leg) => leg.route_uid) ?? [])
            : []
        }
        selectedServiceCodes={
          focusSelectedVehicle
            ? (journey?.selectedOption?.legs?.filter((leg) => leg.transport_mode === activeMapMode).map((leg) => leg.route_code) ?? [])
            : []
        }
        selectedRouteUid={
          focusSelectedVehicle
            ? (journey?.selectedOption?.legs?.find((leg) => leg.transport_mode === activeMapMode)?.route_uid
              ?? (journey?.selectedOption?.transport_mode === activeMapMode ? journey.selectedOption.route_uid : null))
            : null
        }
        selectedServiceCode={
          focusSelectedVehicle
            ? (journey?.selectedOption?.legs?.find((leg) => leg.transport_mode === activeMapMode)?.route_code
              ?? (journey?.selectedOption?.transport_mode === activeMapMode ? journey.selectedOption.route_code : null))
            : null
        }
        horizon={rush ? rush.offset : horizon}
        timeLabel={rush ? rush.label.toUpperCase() : null}
        scenarioKey={scenario.scenario}
        extras={extras}
        focus={focus}
        onLocate={handleLocateMe}
        onPickStop={(stop) => openStop({ ...stop, mode: activeMapMode })}
        onOpenCoach={(v) => onInspectCoach(v.routeUid ?? '', v.id, v.mode)}
        extrasControls={
          <>
            <label className="flex cursor-pointer items-center justify-between rounded-xl px-2 py-1.5 font-semibold hover:bg-well">
              Rain
              <input type="checkbox" checked={showWeatherOverlay} onChange={(e) => setShowWeatherOverlay(e.target.checked)} className="h-4 w-4 accent-moss" />
            </label>
            <label className="flex cursor-pointer items-center justify-between rounded-xl px-2 py-1.5 font-semibold hover:bg-well">
              Traffic alerts
              <input type="checkbox" checked={showTrafficIncidents} onChange={(e) => setShowTrafficIncidents(e.target.checked)} className="h-4 w-4 accent-moss" />
            </label>
          </>
        }
      />

      {/* Bottom TIME YOUR JOURNEY Slider */}
      <div className="rounded-2xl border border-line bg-card px-4 py-3">
        <div className="mb-2 flex items-center justify-between text-[13px]">
          <span className="inline-flex items-center gap-1.5 font-bold uppercase tracking-wider text-ink">
            <Clock className="h-3.5 w-3.5 text-moss" />
            TIME YOUR JOURNEY
          </span>
          <span className="font-bold text-moss">
            {rush ? `${rush.label} forecast` : horizon === 0 ? 'Now (Live)' : `+${horizon} min predicted crowd`}
          </span>
        </div>
        <div className="grid grid-cols-5 gap-1.5">
          {HORIZONS.map((h) => (
            <button
              key={h}
              type="button"
              onClick={() => {
                setRush(null);
                setHorizon(h);
              }}
              className={`rounded-xl py-2 text-[12.5px] sm:py-1.5 sm:text-[13px] font-bold transition ${
                !rush && horizon === h ? 'bg-sun text-ink' : 'bg-well text-ink-muted hover:text-ink'
              }`}
            >
              {h === 0 ? 'Now' : `+${h}m`}
            </button>
          ))}
        </div>
      </div>

      {/* Compare Alternate Modes Drawer */}
      {showCompareDrawer && (
        <div className="rounded-3xl border border-moss/40 bg-card p-5">
          <div className="flex items-center justify-between gap-2">
            <div>
              <p className="text-[11.5px] font-bold uppercase tracking-wider text-moss">Compare Alternate Modes</p>
              <h2 className="text-base font-bold text-ink">
                {journey?.origin || 'Tambaram'} → {journey?.destination || 'Guindy'}
              </h2>
            </div>
            <button
              type="button"
              onClick={() => setShowCompareDrawer(false)}
              className="rounded-full bg-ink/8 p-1.5 text-ink-muted hover:text-ink"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          {loadingCompare ? (
            <p className="mt-3 text-[13px] text-ink-muted">Checking Bus, Metro, Suburban &amp; mixed-mode links...</p>
          ) : !comparison ? (
            <p className="mt-3 text-[13px] text-ink-muted">Unable to load corridor comparison right now.</p>
          ) : (
            <div className="mt-3 grid grid-cols-1 gap-2.5 sm:grid-cols-2">
              {comparison.comparisons.map((item) => (
                <div key={item.mode_key} className="rounded-2xl border border-line bg-well p-3.5 text-[13px]">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-bold text-ink">{item.mode_label}</span>
                    {item.available && item.option ? (
                      <CrowdBadge level={item.option.crowd_level} occupancyPct={item.option.estimated_occupancy_pct} compact />
                    ) : (
                      <span className="rounded-full bg-ink/10 px-2 py-0.5 text-[11.5px] text-ink-muted">
                        Not Connected
                      </span>
                    )}
                  </div>
                  {item.available && item.option ? (
                    <div className="mt-2 space-y-1 text-[12.5px] text-ink-soft">
                      <div className="font-bold text-moss">
                        {item.option.route_code} · {item.option.estimated_travel_min} min ({item.option.transfer_count} transfer{item.option.transfer_count === 1 ? '' : 's'})
                      </div>
                      <div>Next dep: {item.option.suggested_departure} · Est. crowd {Math.round(item.option.estimated_occupancy_pct)}%</div>
                      <button
                        type="button"
                        onClick={() => onInspectCoach(item.option!.route_uid, null, item.option!.transport_mode)}
                        className="mt-1 inline-flex items-center gap-1 font-bold text-moss hover:underline"
                      >
                        Open Coach X-Ray →
                      </button>
                    </div>
                  ) : (
                    <p className="mt-2 text-[12.5px] text-ink-muted">{item.message}</p>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {error && (
        <div className="rounded-2xl border border-red-500/30 bg-red-50 p-3 text-[13px] text-packed-ink">{error}</div>
      )}

      {/* Selected Stop / Station Info Drawer */}
      {selectedStop && (
        <div className="rounded-3xl border border-moss/40 bg-card p-5">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <div className="flex flex-wrap items-center gap-2 text-[12.5px] font-bold uppercase tracking-wider text-moss">
                <span>{modeLabel(selectedStop.transport_mode)}</span>
                <span>·</span>
                <span>{selectedStop.route_short_name}</span>
                {selectedStop.is_interchange && (
                  <span className="rounded-full bg-sage px-2 py-0.5 text-[11.5px] text-moss">
                    Interchange
                  </span>
                )}
                <span className="rounded-full bg-ink/8 px-2 py-0.5 text-[11.5px] text-ink">
                  {selectedStop.freshness_status}
                </span>
              </div>
              <h2 className="mt-1 text-xl font-bold text-ink">{selectedStop.stop_name}</h2>
              <p className="text-[13px] text-ink-muted">{selectedStop.route_long_name}</p>
            </div>
            <div className="flex items-center gap-2">
              {selectedStop.predicted_crowd_pct !== null ? (
                <CrowdBadge level={selectedStop.crowd_level} occupancyPct={selectedStop.predicted_crowd_pct} />
              ) : (
                <span className="rounded-full bg-ink/10 px-3 py-1 text-[13px] font-bold text-ink-soft">
                  Crowd Estimate Unavailable
                </span>
              )}
              <button
                type="button"
                aria-label="Close stop details"
                onClick={() => setSelectedStop(null)}
                className="rounded-full bg-ink/8 p-1.5 text-ink-muted hover:text-ink"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
          </div>

          <div className="mt-3 grid grid-cols-2 gap-2 rounded-2xl bg-well p-3 text-[13px] sm:grid-cols-4">
            <div>
              <div className="text-[11.5px] text-ink-muted">Estimated Crowd</div>
              <div className="font-bold text-ink">
                {selectedStop.predicted_crowd_pct !== null ? `${Math.round(selectedStop.predicted_crowd_pct)}% (Model Est.)` : 'Unavailable'}
              </div>
            </div>
            <div>
              <div className="text-[11.5px] text-ink-muted">Source Status</div>
              <div className="truncate font-bold text-ink">{selectedStop.freshness_status}</div>
            </div>
            <div>
              <div className="text-[11.5px] text-ink-muted">Est. Queue / Delay</div>
              <div className="font-bold text-ink">
                {selectedStop.waiting_pax !== undefined ? `${Math.round(selectedStop.waiting_pax)} pax` : '--'} ·{' '}
                {selectedStop.delay_sec !== undefined ? `${Math.round(selectedStop.delay_sec)}s` : '--'}
              </div>
            </div>
            <div>
              <div className="text-[11.5px] text-ink-muted">Updated</div>
              <div className="font-bold text-ink">
                {selectedStop.prediction_timestamp
                  ? new Date(selectedStop.prediction_timestamp).toLocaleTimeString()
                  : 'N/A'}
              </div>
            </div>
          </div>

          <div className="mt-4">
            <div className="mb-1.5 text-[13px] font-bold text-ink">Next Departures Here</div>
            {loadingDepartures ? (
              <p className="text-[13px] text-ink-muted">Checking upcoming services...</p>
            ) : departures.length === 0 ? (
              <p className="text-[13px] text-ink-muted">No upcoming departure times found for this stop right now.</p>
            ) : (
              <div className="flex gap-2 overflow-x-auto pb-1">
                {departures.slice(0, 6).map((d, idx) => (
                  <div
                    key={`${d.route_uid}-${idx}`}
                    className="min-w-[130px] shrink-0 rounded-2xl border border-line bg-well px-3 py-2 text-[12.5px]"
                  >
                    <div className="flex items-center justify-between font-bold text-ink">
                      <span>{d.route_short_name || d.route_uid}</span>
                      <span className="text-[11.5px] text-moss">{d.freshness_status}</span>
                    </div>
                    <div className="mt-0.5 text-ink-soft">
                      {d.departure_time || (d.predicted_arrival ? new Date(d.predicted_arrival).toLocaleTimeString() : 'Scheduled')}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          {forecastGrid && forecastGrid.points.length > 0 && (
            <div className="mt-4">
              <div className="mb-1 flex items-center justify-between text-[13px]">
                <span className="font-semibold text-ink-soft">Next 2 Hours Crowd Outlook</span>
                <span className="text-[11.5px] uppercase text-ink-muted">{forecastGrid.source}</span>
              </div>
              <div className="h-32 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart
                    data={forecastGrid.points.map((p) => ({
                      label: p.label,
                      p50Pct: Math.round(p.occ_p50 * 100),
                      p90Pct: Math.round(p.occ_p90 * 100),
                    }))}
                    margin={{ top: 6, right: 8, left: -24, bottom: 0 }}
                  >
                    <CartesianGrid strokeDasharray="3 3" stroke="#DCDDD0" />
                    <XAxis dataKey="label" tick={{ fill: '#5F6057', fontSize: 10 }} interval={3} />
                    <YAxis domain={[0, 100]} tick={{ fill: '#5F6057', fontSize: 10 }} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: '#FAF9F5',
                        border: '1px solid #DCDDD0',
                        borderRadius: '10px',
                        fontSize: '11px',
                      }}
                    />
                    <Area type="monotone" dataKey="p90Pct" name="Peak Est. %" stroke="#EA580C" fill="#EA580C" fillOpacity={0.1} />
                    <Area type="monotone" dataKey="p50Pct" name="Est. Crowd %" stroke="#4D6B2A" strokeWidth={2} fill="#4D6B2A" fillOpacity={0.22} />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            </div>
          )}

          <div className="mt-4 flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => onInspectCoach(selectedStop.route_uid, null, selectedStop.transport_mode)}
              className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-2xl bg-sun px-4 py-2.5 text-[13px] font-bold text-ink"
            >
              <TrainFront className="h-4 w-4" /> Open Coach X-Ray
            </button>
            <button
              type="button"
              onClick={() => onPlanFromStop(selectedStop.stop_name)}
              className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-2xl border border-line bg-well px-4 py-2.5 text-[13px] font-bold text-ink hover:border-moss/40"
            >
              <Navigation className="h-4 w-4 text-moss" /> Plan From Here
            </button>
          </div>
        </div>
      )}

      {!selectedStop && (
        <p className="rounded-2xl border border-line bg-card p-4 text-center text-[13px] text-ink-muted">
          {loading ? 'Loading stop forecasts...' : `Tap a ${activeMapMode === 'bus' ? 'bus' : 'train'} to see how full it is likely to be, or a ${activeMapMode === 'bus' ? 'stop' : 'station'} for its next departures.`}
        </p>
      )}
    </section>
  );
}
