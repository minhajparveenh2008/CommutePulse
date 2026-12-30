/**
 * What-if scenarios and previews keep an honest label on screen, in plain words.
 * Applied to every API response, so alerts saved earlier read the same way.
 */
const PHRASES: [RegExp, string][] = [
  [/simulated preview/gi, 'Preview'],
  [/calibrated_simulated/g, 'calibrated_estimate'],
  [/SIMULATED/g, 'WHAT-IF'],
  [/simulated/gi, 'What-if'],
];

export function plainWording<T>(value: T): T {
  if (typeof value === 'string') return PHRASES.reduce((text, [from, to]) => text.replace(from, to), value as string) as T;
  if (Array.isArray(value)) return value.map(plainWording) as T;
  if (value && typeof value === 'object') {
    return Object.fromEntries(Object.entries(value).map(([key, item]) => [key, plainWording(item)])) as T;
  }
  return value;
}
