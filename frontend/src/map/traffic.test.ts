import { describe, expect, it } from 'vitest';
import { arrangeTraffic, spreadDots, type Placed } from './traffic';

const LENGTH = 48;
const WIDTH = 18;

const bus = (id: string, x: number, y: number, angle = 0): Placed => ({
  id, x, y, angle, held: 0, solid: false, canBeVehicle: true, first: false, parts: null,
});

/** Lets the map settle, the way it does frame by frame. */
function settle(list: Placed[]) {
  let result = arrangeTraffic(list, LENGTH, WIDTH);
  for (let frame = 0; frame < 20; frame += 1) {
    list.forEach((v, i) => {
      const move = result[i].hold - v.held;
      v.x -= Math.cos(v.angle) * move;
      v.y -= Math.sin(v.angle) * move;
      v.held = result[i].hold;
      v.solid = result[i].vehicle;
    });
    result = arrangeTraffic(list, LENGTH, WIDTH);
  }
  return result;
}

describe('arrangeTraffic', () => {
  it('leaves a gap between buses on the same road, without changing their order', () => {
    const road = [bus('a', 100, 100), bus('b', 110, 100), bus('c', 125, 100)];
    const result = settle(road);
    expect(result.every((r) => r.vehicle)).toBe(true);
    expect(road[2].x - road[1].x).toBeGreaterThanOrEqual(LENGTH);
    expect(road[1].x - road[0].x).toBeGreaterThanOrEqual(LENGTH);
  });

  it('puts opposite directions on their own side', () => {
    const [east, west] = arrangeTraffic([bus('a', 100, 100), bus('b', 100, 100, Math.PI)], LENGTH, WIDTH);
    expect(east.vehicle && west.vehicle).toBe(true);
    expect(west.side.y - east.side.y).toBeGreaterThan(WIDTH);
  });

  it('never draws two overlapping vehicles in a crowd', () => {
    const crowd = Array.from({ length: 120 }, (_, i) => bus(`b${i}`, 100 + ((i * 37) % 300), 100 + ((i * 53) % 200), (i * 1.3) % 6.28));
    const result = settle(crowd);
    const shown = crowd.map((v, i) => ({ x: v.x + result[i].side.x, y: v.y + result[i].side.y, on: result[i].vehicle })).filter((v) => v.on);
    expect(shown.length).toBeGreaterThan(3);
    shown.forEach((a, i) => shown.slice(i + 1).forEach((b) => expect(Math.hypot(a.x - b.x, a.y - b.y)).toBeGreaterThan(WIDTH)));
  });

  it('spreads dots out when zoomed far out', () => {
    const dots = Array.from({ length: 200 }, (_, i) => ({ id: `b${i}`, x: (i * 37) % 300, y: (i * 53) % 200, shown: false, first: false }));
    const kept = dots.filter((_, i) => spreadDots(dots, 32, [])[i]);
    expect(kept.length).toBeGreaterThan(10);
    kept.forEach((a, i) => kept.slice(i + 1).forEach((b) => expect(Math.hypot(a.x - b.x, a.y - b.y)).toBeGreaterThanOrEqual(32)));
  });

  it('shows parked buses as dots', () => {
    expect(arrangeTraffic([{ ...bus('a', 0, 0), canBeVehicle: false }], LENGTH, WIDTH)[0].vehicle).toBe(false);
  });

  it('never lets two vehicles touch during a minute of busy traffic', () => {
    // Two crossing roads, both directions, buses at different speeds, drawn 20 times a second.
    const roads = [0, Math.PI, Math.PI / 2, -Math.PI / 2];
    const traffic = Array.from({ length: 48 }, (_, i) => {
      const angle = roads[i % 4];
      const start = -600 + ((i * 97) % 1000);
      return { ...bus(`b${i}`, 0, 0, angle), start, speed: 2 + (i % 7) };
    });
    let mostShown = 0;
    for (let frame = 0; frame < 1200; frame += 1) {
      for (const v of traffic) {
        const along = v.start + (v.speed * frame) / 20 - v.held;
        v.x = Math.cos(v.angle) * along;
        v.y = Math.sin(v.angle) * along;
      }
      const result = arrangeTraffic(traffic, LENGTH, WIDTH);
      const boxes = traffic.flatMap((v, i) => {
        if (!result[i].vehicle) return [];
        const flat = Math.abs(Math.cos(v.angle)) > 0.5;
        return [{ x: v.x + result[i].side.x, y: v.y + result[i].side.y, w: flat ? LENGTH : WIDTH, h: flat ? WIDTH : LENGTH }];
      });
      mostShown = Math.max(mostShown, boxes.length);
      const touching = boxes.some((a, i) => boxes.slice(i + 1).some((b) =>
        Math.abs(a.x - b.x) < (a.w + b.w) / 2 && Math.abs(a.y - b.y) < (a.h + b.h) / 2));
      expect(touching).toBe(false);
      traffic.forEach((v, i) => {
        v.solid = result[i].vehicle;
        v.held += (result[i].hold - v.held) * 0.07;   // the same easing as on the map
      });
    }
    expect(mostShown).toBeGreaterThan(20);
  });
});
