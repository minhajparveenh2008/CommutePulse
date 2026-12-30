/** Rush hours that can be shown at any time of day, in minutes after midnight. */
export const RUSH_HOURS = [
  { label: '9 AM rush', minute: 9 * 60 + 15 },
  { label: '6 PM rush', minute: 18 * 60 + 15 },
];

const IST_MINUTES = 330;

/** Minutes from now to that time today in Chennai; negative when it has passed. */
export const minutesFromNow = (minute: number) => minute - Math.floor((Date.now() / 60_000 + IST_MINUTES) % 1440);
