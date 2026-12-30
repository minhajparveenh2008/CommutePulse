import { useEffect, useRef, useState } from 'react';
import { CrowdBadge } from '../components/CrowdBadge';
import { JourneyServicePanel } from '../components/JourneyServicePanel';
import { VehicleIcon } from '../components/VehicleIcon';
import { VehiclePicker } from '../components/VehiclePicker';
import { VehicleXRay } from '../components/VehicleXRay';
import { RUSH_HOURS, minutesFromNow } from '../map/shownTime';
import { api } from '../services/api';
import type { ScenarioState, SelectedJourneyContext, TransportMode } from '../types/commutepulse';
import type { XRayResponse, XRayVehicle } from '../xray/xrayTypes';

const MODES: [TransportMode, string][] = [['bus', 'Bus'], ['metro', 'Metro'], ['suburban_train', 'Suburban Train']];
const REFRESH_MS = 30_000;
const TYPING_PAUSE_MS = 250;

interface CoachXRayPageProps {
  scenario: ScenarioState;
  journey: SelectedJourneyContext;
  /** Route opened from another page; its vehicles are listed first. */
  initialRouteUid?: string;
}

function startMode(journey: SelectedJourneyContext): TransportMode {
  if (journey.selectedOption) return journey.selectedOption.transport_mode;
  return journey.travelMode === 'metro' || journey.travelMode === 'suburban_train' ? journey.travelMode : 'bus';
}

export function CoachXRayPage({ scenario, journey, initialRouteUid }: CoachXRayPageProps) {
  const openedRoute = initialRouteUid || journey.selectedOption?.route_uid || undefined;
  const [mode, setMode] = useState<TransportMode>(() => startMode(journey));
  const [query, setQuery] = useState('');
  const [vehicleId, setVehicleId] = useState<string | undefined>(journey.selectedVehicleId ?? undefined);
  const [rush, setRush] = useState<(typeof RUSH_HOURS)[number] | null>(null);
  const [data, setData] = useState<XRayResponse | null>(null);
  const [failed, setFailed] = useState(false);
  const vehicleRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let active = true;
    const load = () =>
      api
        .getXRay(mode, { q: query.trim(), vehicle: vehicleId, route: openedRoute, horizonMinutes: rush ? minutesFromNow(rush.minute) : 0 })
        .then((res) => {
          if (!active) return;
          setData(res);
          setFailed(false);
        })
        .catch(() => active && setFailed(true));
    const first = window.setTimeout(load, query ? TYPING_PAUSE_MS : 0);
    const again = window.setInterval(load, REFRESH_MS);
    return () => {
      active = false;
      window.clearTimeout(first);
      window.clearInterval(again);
    };
  }, [mode, query, vehicleId, openedRoute, rush, scenario.scenario]);

  const changeMode = (next: TransportMode) => {
    if (next === mode) return;
    setMode(next);
    setQuery('');
    setVehicleId(undefined);
    setData(null);
  };

  const showVehicle = (picked: XRayVehicle) => {
    setVehicleId(picked.id);
    // On phones the vehicle is below the list, so bring it into view.
    if (window.matchMedia?.('(max-width: 1023px)').matches) vehicleRef.current?.scrollIntoView({ behavior: 'smooth' });
  };

  const changeTime = (next: typeof rush) => {
    if (next === rush) return;
    setRush(next);
    setData(null);   // numbers of the other time must not stay on screen
  };

  const vehicle = data?.selected ?? null;
  const hasJourney = Boolean(journey.origin && journey.destination);

  return (
    <section className="space-y-5">
      <div className="overflow-hidden rounded-3xl border border-line bg-card">
        <div className="flex items-center gap-4 bg-night p-5 text-white">
          <span className="flex h-16 w-[72px] shrink-0 items-center justify-center rounded-2xl bg-sun">
            <VehicleIcon mode={mode} className={mode === 'bus' ? 'h-9' : 'h-12'} />
          </span>
          <div>
            <p className="text-[12px] font-bold uppercase tracking-[0.12em] text-sun">The crowd X-Ray</p>
            <h1 className="mt-0.5 text-xl font-bold">See where the space is</h1>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-3 p-4">
          <div className="grid w-full grid-cols-[1fr_1fr_1.6fr] gap-2 sm:w-auto sm:flex-1 sm:grid-cols-3" role="group" aria-label="Transport mode">
            {MODES.map(([m, label]) => (
              <button
                key={m}
                type="button"
                aria-pressed={mode === m}
                onClick={() => changeMode(m)}
                className={`h-11 whitespace-nowrap rounded-2xl border px-1 text-[13.5px] font-bold sm:text-sm transition ${mode === m ? 'border-ink bg-sun' : 'border-line hover:border-ink-muted'}`}
              >
                {label}
              </button>
            ))}
          </div>
          <div role="group" aria-label="Time shown" className="flex w-full sm:w-auto rounded-2xl border border-line p-1">
            {[null, ...RUSH_HOURS].map((slot) => (
              <button
                key={slot?.label ?? 'now'}
                type="button"
                aria-pressed={rush === slot}
                onClick={() => changeTime(slot)}
                className={`flex-1 whitespace-nowrap rounded-xl px-3 py-2 sm:py-1.5 text-[12.5px] font-bold transition ${rush === slot ? 'bg-sun' : 'text-ink-muted hover:text-ink'}`}
              >
                {slot?.label ?? 'Now'}
              </button>
            ))}
          </div>
        </div>
      </div>

      {failed && (
        <p role="alert" className="rounded-2xl border border-red-500/30 bg-red-50 p-3 text-[13px] text-packed-ink">
          Could not load the X-Ray. Trying again shortly.
        </p>
      )}

      <div className="grid items-start gap-5 lg:grid-cols-[320px_minmax(0,1fr)]">
        <VehiclePicker
          mode={mode}
          query={query}
          vehicles={data?.vehicles ?? []}
          total={data?.total ?? 0}
          selectedId={vehicle?.id ?? null}
          loading={!data}
          onQueryChange={setQuery}
          onSelect={showVehicle}
        />
        <div ref={vehicleRef} className="cp-card min-w-0 scroll-mt-20">
          {vehicle ? (
            <>
              <div className="mb-4 flex flex-wrap items-start justify-between gap-2">
                <div className="min-w-0">
                  <h2 className="text-xl font-bold">{vehicle.code} <span className="font-semibold text-ink-soft">{vehicle.title}</span></h2>
                  <p className="text-[13px] text-ink-muted">{[vehicle.place, vehicle.detail].filter(Boolean).join(' · ')}</p>
                </div>
                <CrowdBadge level={vehicle.level} occupancyPct={vehicle.pct} />
              </div>
              <VehicleXRay vehicle={vehicle} mode={mode} />
            </>
          ) : data ? (
            <p className="py-12 text-center text-sm text-ink-muted">Choose a {mode === 'bus' ? 'bus' : 'train'} to see inside it.</p>
          ) : (
            <div className="h-72 animate-pulse rounded-2xl bg-ink/8" aria-label="Loading" />
          )}
        </div>
      </div>

      {hasJourney && <JourneyServicePanel key={mode} journey={journey} mode={mode} initialRouteUid={openedRoute} />}
    </section>
  );
}
