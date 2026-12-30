import { Search } from 'lucide-react';
import type { TransportMode } from '../types/commutepulse';
import type { XRayVehicle } from '../xray/xrayTypes';
import { CROWD_META } from './CrowdBadge';

const WORDS: Record<TransportMode, { title: string; hint: string; many: string }> = {
  bus: { title: 'Choose your bus', hint: 'Bus or route, e.g. 21G', many: 'buses' },
  metro: { title: 'Choose your metro', hint: 'Line, station or time', many: 'trains' },
  suburban_train: { title: 'Choose your train', hint: 'Train number, station or time', many: 'trains' },
};

interface VehiclePickerProps {
  mode: TransportMode;
  query: string;
  vehicles: XRayVehicle[];
  total: number;
  selectedId: string | null;
  loading: boolean;
  onQueryChange: (query: string) => void;
  onSelect: (vehicle: XRayVehicle) => void;
}

export function VehiclePicker({ mode, query, vehicles, total, selectedId, loading, onQueryChange, onSelect }: VehiclePickerProps) {
  const words = WORDS[mode];
  return (
    <div className="cp-card flex min-w-0 flex-col gap-3 !p-4">
      <div className="flex items-baseline justify-between gap-2">
        <h2 className="text-lg font-bold">{words.title}</h2>
        {!loading && <span className="text-[12.5px] text-ink-muted">{total.toLocaleString('en-IN')} {words.many}</span>}
      </div>
      <label className="flex items-center gap-2 rounded-2xl border border-line bg-white px-3 focus-within:border-ink">
        <Search className="h-4 w-4 shrink-0 text-ink-muted" />
        <input
          type="search"
          value={query}
          onChange={(e) => onQueryChange(e.target.value)}
          placeholder={words.hint}
          aria-label={words.hint}
          className="h-11 w-full min-w-0 bg-transparent text-sm outline-none"
        />
      </label>
      {!loading && !vehicles.length && (
        <p className="rounded-2xl bg-well p-3 text-[13px] text-ink-soft">
          {query ? `Nothing running matches “${query}”.` : `No ${words.many} are running at this time. Try a rush hour.`}
        </p>
      )}
      <ul className="-mr-2 max-h-72 space-y-1 overflow-y-auto pr-2 lg:max-h-[520px]" aria-label={words.title}>
        {vehicles.map((v) => {
          const chosen = v.id === selectedId;
          return (
            <li key={v.id}>
              <button
                type="button"
                aria-pressed={chosen}
                onClick={() => onSelect(v)}
                className={`flex w-full items-center gap-3 rounded-2xl border px-3 py-2 text-left transition ${chosen ? 'border-ink bg-sage' : 'border-transparent hover:bg-well'}`}
              >
                <span className="min-w-0 flex-1">
                  <span className="block text-sm font-bold leading-snug">{v.code} <span className="font-semibold text-ink-soft">{v.title}</span></span>
                  <span className="mt-0.5 block text-[12.5px] text-ink-muted">{[v.place, v.detail].filter(Boolean).join(' · ')}</span>
                </span>
                <span className="inline-flex shrink-0 items-center gap-1.5 text-[13px] font-bold">
                  <i className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: CROWD_META[v.level].color }} />{v.pct}%
                </span>
              </button>
            </li>
          );
        })}
      </ul>
      {total > vehicles.length && <p className="text-[12.5px] text-ink-muted">Showing {vehicles.length}. Search to find yours.</p>}
    </div>
  );
}
