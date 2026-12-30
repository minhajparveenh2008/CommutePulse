import { describe, expect, it } from 'vitest';
import { painted, rankLoads } from './crowdColor';
import type { CrowdValue } from './mapTypes';

const value = (pct: number): CrowdValue => ({ pct, level: pct > 50 ? 'moderate' : 'low' });

describe('compare colours', () => {
  it('gives a mix even when every vehicle is quiet', () => {
    const loads = Array.from({ length: 20 }, (_, i) => 10 + i);
    const levels = new Set(loads.map((pct) => painted(value(pct), rankLoads(loads)).level));
    expect(levels).toEqual(new Set(['low', 'moderate', 'very_high']));
  });

  it('never paints a crowded vehicle green', () => {
    const loads = [70, 80, 90, 95];
    expect(painted(value(70), rankLoads(loads)).level).not.toBe('low');
  });

  it('leaves the forecast alone when colours show fullness', () => {
    expect(painted(value(30), null)).toEqual(value(30));
  });
});
