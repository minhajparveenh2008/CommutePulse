import type { CrowdLevel, TransportMode } from '../types/commutepulse';

export const CROWD_META: Record<
  CrowdLevel,
  { label: string; shortLabel: string; color: string; inkColor: string; tint: string; pillClass: string }
> = {
  low: {
    label: 'Not crowded',
    shortLabel: 'Not crowded',
    color: '#65A30D',
    inkColor: '#4D6B2A',
    tint: '#D9E1C4',
    pillClass: 'bg-[#eaf0df] text-low-ink',
  },
  moderate: {
    label: 'Crowded',
    shortLabel: 'Crowded',
    color: '#F59E0B',
    inkColor: '#8A4B00',
    tint: '#EBE1C3',
    pillClass: 'bg-[#fdf3d3] text-moderate-ink',
  },
  high: {
    label: 'Very crowded',
    shortLabel: 'Very crowded',
    color: '#EA580C',
    inkColor: '#9A3412',
    tint: '#F0D9C4',
    pillClass: 'bg-[#fdeadd] text-high-ink',
  },
  very_high: {
    label: 'Packed',
    shortLabel: 'Packed',
    color: '#DC2626',
    inkColor: '#B91C1C',
    tint: '#E8D2C7',
    pillClass: 'bg-[#fee9e7] text-packed-ink',
  },
};

export function modeLabel(mode: TransportMode): string {
  if (mode === 'bus') return 'City Bus';
  if (mode === 'suburban_train') return 'Electric Train';
  return 'Metro';
}

/** What to look for at the stop: "Bus 21G", "Metro Blue Line", or both legs of a connection. */
export function serviceName(s: { transport_mode: TransportMode; route_code: string; combo_mode?: string | null }): string {
  if (s.combo_mode) return s.route_code;
  if (s.transport_mode === 'bus') return `Bus ${s.route_code}`;
  return s.transport_mode === 'metro' ? `Metro ${s.route_code} Line` : `Train ${s.route_code}`;
}

export function CrowdBadge({
  level,
  occupancyPct,
  compact = false,
}: {
  level: CrowdLevel;
  occupancyPct?: number;
  compact?: boolean;
}) {
  const meta = CROWD_META[level] ?? CROWD_META.moderate;
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-xl px-2.5 py-1 text-[13px] font-bold ${meta.pillClass}`}
    >
      <span className="h-2 w-2 rounded-full" style={{ backgroundColor: meta.color }} />
      {compact ? meta.shortLabel : meta.label}
      {occupancyPct !== undefined && <span className="opacity-90">· {Math.round(occupancyPct)}%</span>}
    </span>
  );
}

/** Colour key for the four crowd levels used across the app. */
export function CrowdLegend({
  className = '',
  showUnavailable = false,
}: {
  className?: string;
  showUnavailable?: boolean;
}) {
  return (
    <div className={`flex flex-wrap gap-x-6 gap-y-1 text-[12.5px] text-ink-soft ${className}`}>
      {Object.values(CROWD_META).map((meta) => (
        <span key={meta.shortLabel} className="inline-flex items-center gap-1.5">
          <i className="h-2 w-2 rounded-full" style={{ backgroundColor: meta.color }} /> {meta.shortLabel}
        </span>
      ))}
      {showUnavailable && (
        <span className="inline-flex items-center gap-1.5">
          <i className="h-2 w-2 rounded-full bg-ink-muted" /> <span>Data unavailable</span>
        </span>
      )}
    </div>
  );
}
