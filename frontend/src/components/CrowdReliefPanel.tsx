import { ArrowRight, CheckCircle2 } from 'lucide-react';
import type { CalmerOption, CrowdRelief, RecommendationCandidate } from '../types/commutepulse';
import { CrowdBadge, serviceName } from './CrowdBadge';
import { VehicleIcon } from './VehicleIcon';

interface CrowdReliefPanelProps {
  relief: CrowdRelief;
  selected: RecommendationCandidate;
  onPickTime: (departureTime: string) => void;
  onPickOption: (option: RecommendationCandidate) => void;
}

function shiftLabel(minutes: number): string {
  const abs = Math.abs(minutes);
  const text = abs < 60 ? `${abs} min` : `${Math.floor(abs / 60)} hr${abs % 60 ? ` ${abs % 60} min` : ''}`;
  return `${text} ${minutes < 0 ? 'earlier' : 'later'}`;
}

function Row({ item, note, action, chosen, onPick }: { item: CalmerOption; note: string; action: string; chosen?: boolean; onPick: () => void }) {
  const { option } = item;
  return (
    <li className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-0 last:pb-0">
      <div>
        <p className="flex items-center gap-2 text-lg font-bold">
          <VehicleIcon mode={option.transport_mode} className="h-6 shrink-0" /> {serviceName(option)}
        </p>
        <p className="mt-0.5 text-sm text-white/75">
          {option.suggested_departure} → {option.estimated_arrival} · {note}
        </p>
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <CrowdBadge level={option.crowd_level} occupancyPct={option.estimated_occupancy_pct} />
          <span className="text-[13px] text-white/75">{Math.abs(Math.round(item.occupancy_change_pct))} points less crowded</span>
        </div>
      </div>
      {chosen ? (
        <span className="inline-flex items-center gap-1 text-sm font-bold text-mint">
          <CheckCircle2 className="h-4 w-4" /> Selected
        </span>
      ) : (
        <button
          type="button"
          aria-label={`${action}: ${serviceName(option)} at ${option.suggested_departure}`}
          onClick={onPick}
          className="inline-flex items-center gap-1 text-sm font-bold text-sun hover:underline"
        >
          {action} <ArrowRight className="h-4 w-4" />
        </button>
      )}
    </li>
  );
}

/** Shown when the usual service is crowded: exact calmer buses or trains, calmer times, and what to avoid. */
export function CrowdReliefPanel({ relief, selected, onPickTime, onPickOption }: CrowdReliefPanelProps) {
  const crowded = relief.crowded_service;
  return (
    <div className="space-y-3">
      <div role="alert" className="rounded-xl bg-[#3e2220] px-4 py-3 text-[#ffd9d3]">
        <p className="flex items-center gap-2 text-[15px] font-semibold">
          <span className="h-2 w-2 shrink-0 rounded-full bg-[#f87171]" />
          <span>
            Crowded: {serviceName(crowded)} at {crowded.suggested_departure} · about {Math.round(crowded.estimated_occupancy_pct)}% full
          </span>
        </p>
        <p className="mt-1 text-sm">{relief.message}</p>
      </div>

      <div className="grid gap-3 md:grid-cols-2">
        <div className="rounded-2xl border border-[#8fa564] bg-night-green p-4 sm:p-5">
          <h3 className="text-[12px] font-bold uppercase tracking-wide text-sun">Less crowded, take these</h3>
          {relief.calmer_options.length > 0 ? (
            <ul className="mt-3 divide-y divide-[#4a5a38]">
              {relief.calmer_options.map((item) => (
                <Row
                  key={`${item.option.route_code}-${item.option.suggested_departure}`}
                  item={item}
                  note={item.option.transfer_count === 0 ? 'Direct' : `Change at ${item.option.transfer_point || 'hub'}`}
                  action="Take this"
                  chosen={
                    item.option.route_code === selected.route_code && item.option.suggested_departure === selected.suggested_departure
                  }
                  onPick={() => onPickOption(item.option)}
                />
              ))}
            </ul>
          ) : (
            <p className="mt-3 text-sm text-white/75">Every service around {relief.requested_time} is forecast to be busy.</p>
          )}
        </div>

        <div className="rounded-2xl border border-night-line bg-night-soft p-4 sm:p-5">
          <h3 className="text-[12px] font-bold uppercase tracking-wide text-white/80">Travel at a calmer time</h3>
          {relief.better_times.length > 0 ? (
            <ul className="mt-3 divide-y divide-night-line">
              {relief.better_times.map((item) => (
                <Row
                  key={item.departure_time}
                  item={item}
                  note={shiftLabel(item.shift_minutes)}
                  action="Use this time"
                  onPick={() => onPickTime(item.option.suggested_departure)}
                />
              ))}
            </ul>
          ) : (
            <p className="mt-3 text-sm text-white/75">No clearly calmer time within 2.5 hours of {relief.requested_time}.</p>
          )}
        </div>
      </div>

      {relief.avoid.length > 0 && (
        <p className="text-sm text-white/75">
          <strong className="text-[#ffb4a8]">Avoid if you can:</strong>{' '}
          {relief.avoid.map((a) => `${serviceName(a)} at ${a.suggested_departure} (${Math.round(a.estimated_occupancy_pct)}%)`).join(', ')}
        </p>
      )}
    </div>
  );
}
