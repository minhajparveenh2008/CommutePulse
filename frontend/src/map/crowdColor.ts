import { CROWD_META } from '../components/CrowdBadge';
import type { CrowdLevel } from '../types/commutepulse';
import type { CrowdValue } from './mapTypes';

type Rgb = [number, number, number];

const toRgb = (hex: string): Rgb => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16)) as Rgb;
const toHex = (rgb: Rgb) => `#${rgb.map((v) => Math.round(v).toString(16).padStart(2, '0')).join('')}`;

export function mix(from: string, to: string, share: number): string {
  const a = toRgb(from);
  const b = toRgb(to);
  return toHex(a.map((v, i) => v + (b[i] - v) * share) as Rgb);
}

/**
 * One colour scale for everything on the map: glow, dots, vehicles, tracks and stations.
 * The colour changes at the same limits as the crowd labels (50, 80 and 100%), and shades slightly in between.
 */
const SCALE: [number, string][] = [
  [0, '#0E9F6E'],
  [20, '#2FAE4E'],
  [35, CROWD_META.low.color],
  [50, '#A3C614'],
  [51, CROWD_META.moderate.color],
  [79, mix(CROWD_META.moderate.color, CROWD_META.high.color, 0.35)],
  [80, CROWD_META.high.color],
  [99, mix(CROWD_META.high.color, CROWD_META.very_high.color, 0.25)],
  [100, CROWD_META.very_high.color],
];

export function crowdColor(pct: number): string {
  for (let i = 1; i < SCALE.length; i += 1) {
    const [hi, color] = SCALE[i];
    if (pct <= hi) {
      const [lo, before] = SCALE[i - 1];
      return mix(before, color, Math.max(0, (pct - lo) / (hi - lo)));
    }
  }
  return SCALE[SCALE.length - 1][1];
}

/** Crowd rounded to steps, so drawn sprites can be reused. No step crosses a crowd limit. */
export function crowdStep(pct: number): number {
  if (pct >= 100) return 100;
  if (pct >= 80) return 80 + Math.floor((pct - 80) / 7) * 7;
  if (pct > 50) return 51 + Math.floor((pct - 51) / 10) * 10;
  return Math.floor(pct / 6) * 6;
}

/**
 * "Compare" colours: how a vehicle ranks among those of its mode right now, instead of how full it is.
 * At quiet hours nearly everything is below 50%, yet some vehicles are still a better choice than others.
 */
export interface Ranking {
  /** Up to this load a vehicle is among the emptier ones. */
  calm: number;
  /** Above this load it is among the fuller ones. */
  busy: number;
}

const CALM_SHARE = 0.35;
const BUSY_SHARE = 0.75;
const CROWDED_FROM = 50;   // a crowded vehicle is never shown green, even when all others are worse

export const RANK_LABEL: Partial<Record<CrowdLevel, string>> = { low: 'Emptier', moderate: 'Average', very_high: 'Fuller' };

export function rankLoads(loads: number[]): Ranking {
  const sorted = [...loads].sort((a, b) => a - b);
  const at = (share: number) => sorted[Math.floor(share * (sorted.length - 1))] ?? 0;
  return { calm: Math.min(CROWDED_FROM, at(CALM_SHARE)), busy: at(BUSY_SHARE) };
}

/** What to paint for a forecast: itself, or its rank when a ranking is given. */
export function painted(crowd: CrowdValue, ranking: Ranking | null): CrowdValue {
  if (!ranking) return crowd;
  if (crowd.pct <= ranking.calm) return { pct: Math.round(10 + (35 * crowd.pct) / Math.max(1, ranking.calm)), level: 'low' };
  return crowd.pct > ranking.busy ? { pct: 100, level: 'very_high' } : { pct: 60, level: 'moderate' };
}
