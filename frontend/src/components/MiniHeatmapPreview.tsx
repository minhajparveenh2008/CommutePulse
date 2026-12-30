import { ArrowRight, Flame, MapPin } from 'lucide-react';
import { CROWD_META } from './CrowdBadge';
import type { HeatmapStopPoint } from '../types/commutepulse';

interface MiniHeatmapPreviewProps {
  stops: HeatmapStopPoint[];
  freshness?: string;
  onOpenFullMap: () => void;
}

export function MiniHeatmapPreview({ stops, freshness, onOpenFullMap }: MiniHeatmapPreviewProps) {
  const previewStops = [...stops]
    .sort((a, b) => b.estimated_occupancy_pct - a.estimated_occupancy_pct)
    .slice(0, 6);

  return (
    <div className="rounded-3xl border border-line bg-card p-4 sm:p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-orange-500/15 text-high-ink">
            <Flame className="h-4 w-4" />
          </div>
          <div>
            <h2 className="text-lg font-bold text-ink">Chennai Crowd Heatmap Snapshot</h2>
            <p className="text-[12.5px] text-ink-muted">
              Predicted crowd pressure across key hubs · {freshness || 'ESTIMATED'}
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={onOpenFullMap}
          className="inline-flex items-center gap-1 rounded-full bg-sun px-3.5 py-1.5 text-[13px] font-bold text-ink transition hover:bg-sun-deep"
        >
          Open Crowd Map <ArrowRight className="h-3.5 w-3.5" />
        </button>
      </div>

      {previewStops.length === 0 ? (
        <div className="mt-3 rounded-2xl bg-well p-4 text-center text-[13px] text-ink-muted">
          Loading Chennai stop crowd preview...
        </div>
      ) : (
        <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-3">
          {previewStops.map((st) => {
            const meta = CROWD_META[st.crowd_level] ?? CROWD_META.moderate;
            return (
              <button
                key={st.stop_uid}
                type="button"
                onClick={onOpenFullMap}
                className="group relative overflow-hidden rounded-2xl border border-line bg-well p-3 text-left transition hover:border-moss/40"
              >
                <div
                  className="pointer-events-none absolute -right-4 -top-4 h-16 w-16 rounded-full opacity-20 blur-md"
                  style={{ backgroundColor: meta.color }}
                />
                <div className="flex items-center justify-between gap-1">
                  <span className="inline-flex items-center gap-1 truncate text-[13px] font-bold text-ink">
                    <MapPin className="h-3 w-3 shrink-0" style={{ color: meta.color }} />
                    <span className="truncate">{st.stop_name}</span>
                  </span>
                </div>
                <div className="mt-1.5 flex items-baseline justify-between">
                  <span className="text-base font-bold" style={{ color: meta.color }}>
                    {Math.round(st.estimated_occupancy_pct)}%
                  </span>
                  <span className="text-[11.5px] font-semibold text-ink-muted">{meta.shortLabel}</span>
                </div>
                <div className="mt-0.5 truncate text-[11.5px] text-ink-muted">{st.route_short_name}</div>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
