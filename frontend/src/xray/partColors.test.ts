import { describe, expect, it } from 'vitest';
import { classifyForTest, vehicleOf } from './testVehicle';
import { partLevels } from './partColors';

describe('partLevels', () => {
  it('compares the parts while the vehicle is not crowded', () => {
    expect(Object.values(partLevels(vehicleOf([25, 32, 38, 45])))).toEqual(['low', 'low', 'moderate', 'very_high']);
  });

  it('never paints a nearly empty part red', () => {
    expect(Object.values(partLevels(vehicleOf([2, 4, 6, 9])))).not.toContain('very_high');
  });

  it('shows how full each part is once the vehicle is crowded', () => {
    const loads = [48, 70, 85, 104];
    expect(Object.values(partLevels(vehicleOf(loads)))).toEqual(loads.map(classifyForTest));
  });
});
