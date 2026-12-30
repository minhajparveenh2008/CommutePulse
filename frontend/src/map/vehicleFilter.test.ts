import { describe, expect, it } from 'vitest';
import { matchesSelectedService } from './VehicleOverlay';

describe('recommended vehicle filtering', () => {
  it('shows all vehicles for the general crowd map', () => {
    expect(matchesSelectedService('MTC:21G', '21G', null, null)).toBe(true);
  });

  it('matches the selected route for journey vehicle focus', () => {
    expect(matchesSelectedService('MTC:21G', '21G', 'MTC:21G', '21G')).toBe(true);
    expect(matchesSelectedService('MTC:18A', '18A', 'MTC:21G', '21G')).toBe(false);
  });

  it('matches a selected train service by route or code', () => {
    expect(matchesSelectedService('SRR:40096', '40096', 'SRR:40096', null)).toBe(true);
    expect(matchesSelectedService('SRR:40096', '40096', null, '40096')).toBe(true);
  });
});
