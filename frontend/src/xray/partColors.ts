import { painted, rankLoads } from '../map/crowdColor';
import type { CrowdLevel } from '../types/commutepulse';
import type { XRayDetail } from './xrayTypes';

const COMPARE_UP_TO = 50;   // while the vehicle is not crowded, its parts are compared with each other
const NEVER_RED_BELOW = 30; // a nearly empty part is not shown red, even when it is the fullest one

export const comparesParts = (vehicle: XRayDetail) => vehicle.pct <= COMPARE_UP_TO;

/**
 * Colour level of each part. In a crowded vehicle it is how full the part is. In a quiet one every part would be
 * green, which hides where the space is, so green, orange and red then mean freest, average and fullest.
 */
export function partLevels(vehicle: XRayDetail): Record<string, CrowdLevel> {
  const ranking = comparesParts(vehicle) ? rankLoads(vehicle.parts.map((p) => p.pct)) : null;
  return Object.fromEntries(
    vehicle.parts.map((part) => {
      const { level } = painted(part, ranking);
      return [part.id, ranking && level === 'very_high' && part.pct < NEVER_RED_BELOW ? 'moderate' : level];
    }),
  );
}
