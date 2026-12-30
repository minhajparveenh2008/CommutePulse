import { ArrowLeft } from 'lucide-react';
import type { CrowdLevel, TransportMode } from '../types/commutepulse';
import { partLevels } from '../xray/partColors';
import type { XRayDetail, XRayPart } from '../xray/xrayTypes';
import { CROWD_META } from './CrowdBadge';
import { getAppLanguage, t } from '../i18n';

const INSIDE = '#FBFBF6';
const EMPTY_SEAT = 'rgb(20 22 25 / 0.13)';

/** Seats filled in proportion to the crowd. A picture of the share, not a count of seats or people. */
function Seats({ pct, color, columns, count }: { pct: number; color: string; columns: number; count: number }) {
  const taken = Math.min(count, Math.max(pct > 0 ? 1 : 0, Math.round((pct / 100) * count)));
  return (
    <span className="grid w-full justify-center gap-[2px] sm:gap-[3px]" style={{ gridTemplateColumns: `repeat(${columns}, minmax(0, 11px))` }} aria-hidden="true">
      {Array.from({ length: count }, (_, i) => (
        <i key={i} className="aspect-square rounded-[3px]" style={{ backgroundColor: i < taken ? color : EMPTY_SEAT }} />
      ))}
    </span>
  );
}

interface PartProps {
  part: XRayPart;
  level: CrowdLevel;
  best: boolean;
}

const partTitle = ({ part, best }: PartProps) => `${part.label}: about ${part.pct}% full${best ? ', most free' : ''}`;

function FreeTag() {
  return <span className="rounded-full bg-ink whitespace-nowrap px-1.5 py-0.5 text-[10px] font-bold uppercase text-white sm:px-2 sm:tracking-wide">Most free</span>;
}

function BusZone(props: PartProps) {
  const { part, level, best } = props;
  const meta = CROWD_META[level];
  return (
    <div
      role="img"
      aria-label={partTitle(props)}
      className={`flex min-h-[112px] flex-col items-center justify-center gap-1.5 rounded-xl border-2 px-1 py-2 ${best ? 'ring-[3px] ring-ink' : ''}`}
      style={{ borderColor: meta.color, backgroundColor: meta.tint }}
    >
      <span className="flex h-5 items-center">{best && <FreeTag />}</span>
      <span className="text-xl font-bold leading-none" style={{ color: meta.inkColor }}>{part.pct}%</span>
      <Seats pct={part.pct} color={meta.color} columns={5} count={10} />
    </div>
  );
}

/** Bus from above, driving to the left: driver's side at the top, both doors at the bottom. */
function BusBody({ vehicle, levels }: { vehicle: XRayDetail; levels: Record<string, CrowdLevel> }) {
  const side = (which: XRayPart['side']) => vehicle.parts.filter((p) => p.side === which);
  const row = (which: XRayPart['side']) => (
    <div className="grid grid-cols-3 gap-2">
      {side(which).map((p) => <BusZone key={p.id} part={p} level={levels[p.id]} best={p.id === vehicle.best} />)}
    </div>
  );
  return (
    <div>
      <div className="mb-2 grid grid-cols-3 gap-2 pl-9 pr-3 text-center text-[12px] font-bold text-ink-soft sm:pl-12 sm:pr-4">
        {side('left').map((p) => <span key={p.id}>{p.row}</span>)}
      </div>
      <div className="flex rounded-l-[34px] rounded-r-2xl border-[3px] border-ink" style={{ backgroundColor: INSIDE }}>
        <div className="flex w-7 shrink-0 flex-col items-center py-4 sm:w-10" aria-hidden="true">
          <i className="h-5 w-5 rounded-full border-[3px] border-ink sm:h-6 sm:w-6" />
          <i className="mt-3 w-2 flex-1 rounded-full bg-[#9fb3b0]" />
        </div>
        <div className="min-w-0 flex-1 py-2.5 pr-2.5">
          {row('right')}
          <p className="py-1 text-center text-[10.5px] font-semibold uppercase tracking-[0.2em] text-ink-muted">Aisle</p>
          {row('left')}
        </div>
      </div>
      <div className="grid grid-cols-3 gap-2 pl-9 pr-3 sm:pl-12 sm:pr-4">
        {['Front door', '', 'Rear door'].map((door, i) => (
          <span key={i} className="flex flex-col items-center text-[12px] font-bold text-ink-soft">
            {door && <><i className="-mt-[3px] mb-1 h-2 w-14 rounded-b bg-sun ring-2 ring-ink" />{door}</>}
          </span>
        ))}
      </div>
    </div>
  );
}

/** Train from the side of the platform, driving to the left. */
function TrainBody({ vehicle, levels }: { vehicle: XRayDetail; levels: Record<string, CrowdLevel> }) {
  const long = vehicle.parts.length > 6;
  const last = vehicle.parts.length - 1;
  return (
    <div>
      {/* A long train is shown in two halves on phones, so every coach stays visible. */}
      <div className={`grid gap-x-1 gap-y-3 ${long ? 'grid-cols-6 sm:grid-cols-12' : 'grid-cols-4'}`}>
        {vehicle.parts.map((part, i) => {
          const meta = CROWD_META[levels[part.id]];
          const best = part.id === vehicle.best;
          return (
            <div key={part.id} className="flex min-w-0 flex-col items-center gap-1.5">
              <span className="flex h-5 items-center whitespace-nowrap">
                {best && (long ? <i className="h-2.5 w-2.5 rotate-45 bg-ink" /> : <FreeTag />)}
              </span>
              <div
                role="img"
                aria-label={partTitle({ part, level: levels[part.id], best })}
                className={`flex w-full flex-col items-center justify-center gap-2 border-2 px-1 py-3 sm:py-4 ${best ? 'ring-[3px] ring-ink' : ''} ${
                  i === 0 ? 'rounded-l-[26px] rounded-r-lg' : i === last ? 'rounded-l-lg rounded-r-[26px]' : 'rounded-lg'
                }`}
                style={{ borderColor: meta.color, backgroundColor: meta.tint }}
              >
                <span className={`font-bold leading-none ${long ? 'text-[13px] sm:text-[15px]' : 'text-lg sm:text-2xl'}`} style={{ color: meta.inkColor }}>{part.pct}%</span>
                <Seats pct={part.pct} color={meta.color} columns={long ? 2 : 4} count={long ? 10 : 20} />
              </div>
              <span className={`text-[12px] ${best ? 'font-bold text-ink' : 'text-ink-muted'}`}>{long ? i + 1 : part.label}</span>
              {part.coach_type && (
                <span className="max-w-full text-center text-[10px] text-ink-muted">{part.coach_type}</span>
              )}
            </div>
          );
        })}
      </div>
      <div className="mt-2 border-t-4 border-dashed border-ink-muted/60" />
    </div>
  );
}

const nameOf = (vehicle: XRayDetail, id: string) => {
  const part = vehicle.parts.find((p) => p.id === id)!;
  return part.row ? `${part.row}, ${part.side} side` : part.label;
};

export function VehicleXRay({ vehicle, mode }: { vehicle: XRayDetail; mode: TransportMode }) {
  const levels = partLevels(vehicle);
  const language = getAppLanguage();
  const best = vehicle.parts.find((p) => p.id === vehicle.best)!;
  const worst = [...vehicle.parts].sort((a, b) => b.pct - a.pct)[0];
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        <div className="rounded-2xl bg-sun px-4 py-3">
          <p className="text-[17px] font-bold">{t(language, 'mostFree')}: {nameOf(vehicle, vehicle.best)} — {best.pct}% full</p>
        </div>
        {worst && (
          <div className="rounded-2xl bg-[#f4e3de] px-4 py-3">
            <p className="text-[17px] font-bold">{t(language, 'mostCrowded')}: {nameOf(vehicle, worst.id)} — {worst.pct}% full</p>
          </div>
        )}
      </div>

      <div className="rounded-2xl bg-[#e9eade] p-3 sm:p-5">
        <p className="mb-2 flex items-center gap-1 text-[12px] font-bold uppercase tracking-wide text-ink-muted">
          <ArrowLeft className="h-3.5 w-3.5" /> Front{mode === 'bus' ? '' : ` · ${vehicle.parts.length} coaches`}
        </p>
        {mode === 'bus' ? <BusBody vehicle={vehicle} levels={levels} /> : <TrainBody vehicle={vehicle} levels={levels} />}
      </div>
    </div>
  );
}
