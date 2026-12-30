import { useEffect, useState } from 'react';
import { AlertCircle, Clock } from 'lucide-react';
import { api } from '../services/api';
import type { HorizonMinutes, JourneyServicesResponse, SelectedJourneyContext, TransportMode } from '../types/commutepulse';
import { modeLabel } from './CrowdBadge';
import { ForecastBars } from './ForecastBars';

interface JourneyServicePanelProps {
  journey: SelectedJourneyContext;
  mode: TransportMode;
  initialRouteUid?: string;
}

/** Departures and forecast for the planned trip, shown under the Coach X-Ray. */
export function JourneyServicePanel({ journey, mode, initialRouteUid }: JourneyServicePanelProps) {
  const [serviceUid, setServiceUid] = useState(initialRouteUid ?? '');
  const [horizon, setHorizon] = useState<HorizonMinutes>(journey.horizonMinutes ?? 15);
  const [journeyData, setJourneyData] = useState<JourneyServicesResponse | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let active = true;
    setFailed(false);
    api
      .getJourneyServices({
        origin: journey.origin,
        destination: journey.destination,
        mode,
        route_uid: serviceUid || undefined,
        travel_date: journey.travelDate || undefined,
        horizon_minutes: horizon,
      })
      .then((res) => active && setJourneyData(res))
      .catch(() => active && setFailed(true));
    return () => {
      active = false;
    };
  }, [journey.origin, journey.destination, journey.travelDate, mode, serviceUid, horizon]);

  if (failed) {
    return <p className="cp-card text-sm text-ink-muted">Departures for your trip could not be loaded.</p>;
  }
  if (!journeyData) {
    return <div className="cp-card h-32 animate-pulse" aria-label="Loading departures" />;
  }
  const activeService = journeyData.selected_service;
  const crowdPred = journeyData.crowd_prediction;
  if (!journeyData.available || !activeService) {
    return (
      <div className="cp-card text-center">
        <AlertCircle className="mx-auto h-7 w-7 text-high-ink" />
        <h2 className="mt-2 text-base font-bold text-ink">No matching service currently available.</h2>
        <p className="mt-1 text-[13px] text-ink-muted">
          No direct {modeLabel(mode)} service connects <strong className="text-ink">{journey.origin}</strong> to{' '}
          <strong className="text-ink">{journey.destination}</strong>. Try another mode above.
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <h2 className="text-xl font-bold">Your trip: {journey.origin} → {journey.destination}</h2>
      {/* 2. Selected Mode & Service Card (strictly filtered to corridor-matching services) */}
      <div className="rounded-3xl border border-line bg-card p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <span className="text-[11.5px] font-bold uppercase tracking-wider text-ink-muted">
              Selected {modeLabel(mode)} Service
            </span>
            <h2 className="mt-0.5 text-lg font-bold text-ink">
              {activeService.route_short_name} — {activeService.route_long_name}
            </h2>
            <p className="mt-0.5 text-[13px] text-ink-muted">Direction: {activeService.direction}</p>
          </div>
          <div className="text-right text-[13px]">
            <div className="font-bold text-moss">Est. {activeService.estimated_duration_min} mins</div>
            <div className="text-[12.5px] text-ink-muted">{activeService.stop_hops} stops</div>
          </div>
        </div>

        <div className="mt-3 grid grid-cols-2 gap-2 rounded-2xl bg-well p-3 text-[13px] sm:grid-cols-3">
          <div>
            <span className="block text-[11.5px] text-ink-muted">Next Departure</span>
            <span className="font-bold text-ink">
              {activeService.next_departure ?? 'Check schedule below'}
            </span>
          </div>
          <div>
            <span className="block text-[11.5px] text-ink-muted">Est. Arrival</span>
            <span className="font-bold text-ink">
              {activeService.estimated_arrival ?? 'Schedule N/A'}
            </span>
          </div>
          <div className="col-span-2 sm:col-span-1">
            <span className="block text-[11.5px] text-ink-muted">Switch Matching Service</span>
            <select
              aria-label="Matching journey service"
              value={activeService.route_uid}
              onChange={(e) => setServiceUid(e.target.value)}
              className="mt-0.5 w-full rounded-lg border border-line bg-card px-2 py-1 text-[13px] font-bold text-ink focus:outline-none"
            >
              {journeyData.services.map((s) => (
                <option key={s.route_uid} value={s.route_uid}>
                  {s.route_short_name} — {s.route_long_name}
                  {s.next_departure ? ` (${s.next_departure})` : ''}
                </option>
              ))}
            </select>
          </div>
        </div>
      </div>

      {/* 3. Upcoming Matching Departures (Future chronological departures for selected stop & mode) */}
      <div className="rounded-3xl border border-line bg-card p-4 sm:p-5">
        <div className="mb-2.5 flex items-center justify-between">
          <h3 className="flex items-center gap-1.5 text-lg font-bold text-ink">
            <Clock className="h-4 w-4 text-moss" />
            Upcoming Matching Departures ({activeService.origin_stop_name})
          </h3>
          <span className="text-[11.5px] font-semibold uppercase text-ink-muted">
            Chronological · {modeLabel(mode)}
          </span>
        </div>
        {journeyData.upcoming_departures.length === 0 ? (
          <p className="rounded-2xl bg-well p-3 text-[13px] text-ink-muted">
            No remaining scheduled {modeLabel(mode)} departures found after current IST time for this exact stop today.
          </p>
        ) : (
          <div className="flex gap-2 overflow-x-auto pb-1">
            {journeyData.upcoming_departures.map((d, idx) => (
              <button
                key={`${d.route_uid}-${d.departure_time}-${idx}`}
                type="button"
                onClick={() => setServiceUid(d.route_uid)}
                className={`min-w-[125px] shrink-0 rounded-2xl border px-3 py-2 text-left transition ${
                  d.route_uid === activeService.route_uid
                    ? 'border-ink bg-sage'
                    : 'border-line bg-well hover:border-line'
                }`}
              >
                <div className="flex items-center justify-between gap-2 text-[13px] font-bold text-ink">
                  <span>{d.route_short_name}</span>
                  <span className="text-[11.5px] text-moss">{d.freshness_status}</span>
                </div>
                <div className="mt-0.5 text-sm font-bold text-moss">{d.departure_time}</div>
                {d.arrival_time && (
                  <div className="text-[11.5px] text-ink-muted">Arr {d.arrival_time}</div>
                )}
              </button>
            ))}
          </div>
        )}
      </div>

      {/* 4. Journey-Bound Service / Stop Crowd Prediction */}
      <div className="rounded-3xl border border-line bg-card p-4 sm:p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <span className="text-[11.5px] font-bold uppercase tracking-wider text-ink-muted">
              Service-Level Crowd Prediction ({horizon === 0 ? 'Now' : `+${horizon}m`})
            </span>
            {crowdPred ? (
              <>
                <div className="mt-0.5 text-sm font-bold text-ink">
                  {crowdPred.associated_stop} · {crowdPred.associated_service}
                </div>
                <div className="mt-0.5 text-[12.5px] text-ink-muted">
                  Updated {new Date(crowdPred.prediction_timestamp).toLocaleTimeString()} · Freshness:{' '}
                  <strong className="text-ink">{crowdPred.data_freshness}</strong> · {crowdPred.confidence}
                </div>
              </>
            ) : (
              <div className="mt-0.5 text-sm font-bold text-ink-soft">Crowd estimate unavailable.</div>
            )}
          </div>
          {crowdPred && (
            <div className="rounded-2xl bg-well px-4 py-2 text-right">
              <div className="text-xl font-bold text-moss">{crowdPred.predicted_load_pct}%</div>
              <div className="text-[11.5px] font-bold uppercase text-ink-soft">
                {crowdPred.crowd_level} · Est.
              </div>
            </div>
          )}
        </div>
      </div>

      <ForecastBars
        routeUid={activeService.route_uid}
        stopUid={activeService.origin_stop_uid}
        mode={mode}
        horizon={horizon}
        onHorizonChange={setHorizon}
      />
    </div>
  );
}
