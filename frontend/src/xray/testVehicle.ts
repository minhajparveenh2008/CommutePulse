import type { CrowdLevel } from '../types/commutepulse';
import type { XRayDetail } from './xrayTypes';

/** Same limits as the backend: above 50, 80 and 100%. */
export const classifyForTest = (pct: number): CrowdLevel =>
  pct >= 100 ? 'very_high' : pct >= 80 ? 'high' : pct > 50 ? 'moderate' : 'low';

/** A train with one coach per load, for tests. */
export function vehicleOf(loads: number[]): XRayDetail {
  const pct = Math.round(loads.reduce((sum, load) => sum + load, 0) / loads.length);
  const parts = loads.map((load, i) => ({
    id: `coach-${i + 1}`, label: `Coach ${i + 1}`, row: null, side: null, pct: load, level: classifyForTest(load),
  }));
  const best = parts.reduce((a, b) => (b.pct < a.pct ? b : a)).id;
  return {
    id: 'suburban_train:1:23', route_uid: 'SRR:40096', code: '40096', title: 'To Chennai Beach', detail: '13:25 from Tambaram',
    place: 'Next: Guindy', pct, level: classifyForTest(pct), parts, best, where: 'At Guindy, wait at the front of the platform.',
    open_to_all: null,
  };
}
