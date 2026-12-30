import type { TransportMode } from '../types/commutepulse';

interface VehicleIconProps {
  mode: TransportMode;
  className?: string;
}

const INK = '#141619';
const SUN = '#FACC15';
const MOSS = '#4D6B2A';
const GLASS = '#232B26';

/** Front view shared by the suburban train (yellow) and the metro (sage, rounder). */
function RailFront({ metro }: { metro: boolean }) {
  return (
    <>
      <path d="M20 14 30 5h16l10 9M38 5V1" fill="none" stroke={INK} strokeWidth="4" />
      <path d="M18 91 25 80M58 91 51 80M15 88h46" fill="none" stroke={INK} strokeWidth="4" />
      <rect x="4" y="14" width="68" height="64" rx={metro ? 26 : 12} fill={metro ? '#DDE3CF' : SUN} stroke={INK} strokeWidth="4" />
      <rect x="13" y="28" width="50" height="27" rx="6" fill={GLASS} />
      <path d="M38 28v27" stroke={metro ? '#DDE3CF' : SUN} strokeWidth="2.5" />
      <path d="M8 60h60v9H8z" fill={metro ? MOSS : INK} />
      <circle cx="18" cy="64.5" r="3.5" fill={SUN} />
      <circle cx="58" cy="64.5" r="3.5" fill={SUN} />
    </>
  );
}

function BusSide() {
  return (
    <>
      <rect x="3" y="4" width="138" height="64" rx="13" fill={SUN} stroke={INK} strokeWidth="5" />
      {[15, 39, 63, 87].map((x) => (
        <rect key={x} x={x} y="16" width="21" height="29" fill={GLASS} />
      ))}
      <rect x="115" y="16" width="16" height="42" fill={GLASS} />
      <path d="M6 53h102" stroke={INK} strokeWidth="6" />
      {[35, 108].map((x) => (
        <g key={x}>
          <circle cx={x} cy="70" r="14" fill={INK} />
          <circle cx={x} cy="70" r="6" fill="#C6C7BB" />
        </g>
      ))}
    </>
  );
}

export function VehicleIcon({ mode, className = 'h-8 w-8' }: VehicleIconProps) {
  return (
    <svg viewBox={mode === 'bus' ? '0 0 144 86' : '0 0 76 94'} className={className} aria-hidden="true">
      {mode === 'bus' ? <BusSide /> : <RailFront metro={mode === 'metro'} />}
    </svg>
  );
}

/** Cream square holding a vehicle icon, used in departure lists. */
export function VehicleTile({ mode }: { mode: TransportMode }) {
  return (
    <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-tile">
      <VehicleIcon mode={mode} className={mode === 'bus' ? 'h-6 w-9' : 'h-8 w-7'} />
    </span>
  );
}

/** The three vehicles on the yellow banners: a small row on phones, large from tablets up. */
export function VehicleRow({ className = '' }: { className?: string }) {
  return (
    <div className={`flex items-end gap-4 md:gap-8 ${className}`}>
      <VehicleIcon mode="suburban_train" className="h-9 md:h-24 lg:h-28" />
      <VehicleIcon mode="metro" className="h-9 md:h-24 lg:h-28" />
      <VehicleIcon mode="bus" className="h-8 -rotate-6 md:h-24 lg:h-28" />
    </div>
  );
}
