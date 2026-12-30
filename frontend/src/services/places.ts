import { useEffect, useState } from 'react';
import { HUB_LIST } from '../config/hubs';
import type { CommuterProfile } from '../types/commutepulse';
import { api } from './api';

/** True when the text matches a known hub or a stop in the Chennai schedules. */
export async function isKnownPlace(name: string): Promise<boolean> {
  const clean = name.trim();
  if (clean.length < 2) return false;
  if (HUB_LIST.some((hub) => hub.toLowerCase() === clean.toLowerCase())) return true;
  return (await api.getStops({ q: clean, limit: 1 })).stops.length > 0;
}

/** Error text for the first area that is not a Chennai stop, or null when all are fine (blank is allowed). */
export async function findUnknownArea(...areas: string[]): Promise<string | null> {
  for (const area of areas.map((a) => a.trim()).filter(Boolean)) {
    // If the check itself fails, do not block the commuter from saving.
    if (!(await isKnownPlace(area).catch(() => true))) {
      return `We couldn't find a Chennai stop called "${area}". Try a nearby station, such as Tambaram or Guindy.`;
    }
  }
  return null;
}

export interface HomeWorkPair {
  home: string;
  work: string;
}

/** The saved home/work shortcut, only when both are real Chennai stops. */
export function useHomeWork(profile: CommuterProfile): HomeWorkPair | null {
  const [pair, setPair] = useState<HomeWorkPair | null>(null);
  const { home_area: home, work_area: work } = profile;
  useEffect(() => {
    let active = true;
    setPair(null);
    if (home && work) {
      Promise.all([isKnownPlace(home), isKnownPlace(work)])
        .then(([homeOk, workOk]) => active && homeOk && workOk && setPair({ home, work }))
        .catch(() => undefined);
    }
    return () => {
      active = false;
    };
  }, [home, work]);
  return pair;
}
