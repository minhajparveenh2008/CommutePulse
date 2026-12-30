import { useEffect, useState } from 'react';
import { api } from '../services/api';
import type { ForecastGridResponse, HorizonMinutes, TransportMode } from '../types/commutepulse';
import { CROWD_META, CrowdLegend } from './CrowdBadge';

interface ForecastBarsProps {
  routeUid: string;
  stopUid: string;
  mode: TransportMode;
  horizon: HorizonMinutes;
  onHorizonChange: (next: HorizonMinutes) => void;
}

const HORIZONS: HorizonMinutes[] = [0, 15, 30, 60, 120];
const BAR_STEP_MIN = 15;

export const horizonLabel = (h: number) => (h === 0 ? 'Now' : h < 60 ? `+${h} min` : `+${h / 60} hr`);

/** "Time your escape": two-hour crowd forecast as bars, with a time slider. */
export function ForecastBars({ routeUid, stopUid, mode, horizon, onHorizonChange }: ForecastBarsProps) {
  const [grid, setGrid] = useState<ForecastGridResponse | null>(null);

  useEffect(() => {
    let active = true;
    setGrid(null);
    api
      .getForecastGrid({ route_uid: routeUid, stop_id: stopUid, mode })
      .then((res) => active && setGrid(res))
      .catch(() => active && setGrid(null));
    return () => {
      active = false;
    };
  }, [routeUid, stopUid, mode]);

  const bars = (grid?.points ?? []).filter((p) => p.horizon_minutes % BAR_STEP_MIN === 0);
  const selected = bars.find((p) => p.horizon_minutes === horizon);

  return (
    <div className="cp-card">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h3 className="text-xl font-bold">Time your escape.</h3>
          <p className="text-sm text-ink-muted">Crowd forecast · {horizonLabel(horizon)}</p>
        </div>
        {selected && (
          <span className={`rounded-xl px-3 py-1.5 text-sm font-bold ${CROWD_META[selected.crowd_level].pillClass}`}>
            {Math.round(selected.occ_p50 * 100)}% full (est.)
          </span>
        )}
      </div>

      <input
        type="range"
        aria-label="Forecast time"
        aria-valuetext={horizonLabel(horizon)}
        min={0}
        max={HORIZONS.length - 1}
        step={1}
        value={HORIZONS.indexOf(horizon)}
        onChange={(e) => onHorizonChange(HORIZONS[Number(e.target.value)])}
        className="cp-slider mt-5 w-full"
      />
      <div className="flex justify-between text-[12.5px] text-ink-muted">
        {HORIZONS.map((h) => (
          <span key={h}>{horizonLabel(h)}</span>
        ))}
      </div>

      {bars.length > 0 && (
        <>
          <div className="mt-6 flex h-36 items-end gap-2 sm:gap-4">
            {bars.map((p) => {
              const pct = Math.round(p.occ_p50 * 100);
              return (
                <div key={p.horizon_minutes} className="flex h-full min-w-0 flex-1 flex-col justify-end text-center text-[12.5px] text-ink-soft">
                  <span className="mb-1">{pct}%</span>
                  <div
                    className={`rounded-t-md ${p.horizon_minutes === horizon ? 'outline-2 outline-offset-3 outline-ink' : ''}`}
                    style={{ height: `${Math.min(100, pct) * 0.8}%`, backgroundColor: CROWD_META[p.crowd_level].color }}
                  />
                </div>
              );
            })}
          </div>
          <div className="mt-2.5 flex justify-between text-[12.5px] text-ink-muted">
            <span>{bars[0].ts}</span>
            <span>{bars[Math.floor(bars.length / 2)].ts}</span>
            <span>{bars[bars.length - 1].ts}</span>
          </div>
          <CrowdLegend className="mt-4" />
        </>
      )}
    </div>
  );
}
