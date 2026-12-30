/**
 * Keeps vehicles on the map from touching. They are drawn larger than life, so on a busy road they would pile up.
 * 1. Each direction keeps to its own (left) side of the road.
 * 2. A bus close behind another on the same road is held back until there is a gap.
 * 3. Where there is still no room, for example at a crossing, it is drawn as a dot, or left out until you zoom in.
 */
export interface Placed {
  id: string;
  /** Screen pixels, with the current hold-back already applied. */
  x: number;
  y: number;
  /** Heading in radians, 0 pointing right. */
  angle: number;
  held: number;
  solid: boolean;
  canBeVehicle: boolean;
  /** The tapped vehicle always keeps its shape. */
  first: boolean;
  /** Coach centres of a train, relative to x and y. */
  parts: { x: number; y: number }[] | null;
}

export interface Arranged {
  hold: number;
  vehicle: boolean;
  side: { x: number; y: number };
}

const LANE = 1.05;         // sideways shift in vehicle widths
const GAP = 1.5;           // bus centre to bus centre, in vehicle lengths
const MAX_HOLD = 2.5;      // never held back further than this many lengths
const PASSES = 4;
const DISC = 0.75;         // a body is checked as a row of discs of this radius, in widths
const ROOM_TO_GROW = 1.15; // a dot needs this much extra room to become a vehicle again, which stops flicker

/** Groups points into square cells, so each is compared only with its neighbours. */
class Grid<T> {
  private readonly cells = new Map<string, T[]>();
  constructor(private readonly size: number) {}

  add(x: number, y: number, value: T) {
    const key = `${Math.floor(x / this.size)},${Math.floor(y / this.size)}`;
    const cell = this.cells.get(key);
    if (cell) cell.push(value);
    else this.cells.set(key, [value]);
  }

  near(x: number, y: number): T[] {
    const cx = Math.floor(x / this.size);
    const cy = Math.floor(y / this.size);
    const found: T[] = [];
    for (let i = cx - 1; i <= cx + 1; i += 1) {
      for (let j = cy - 1; j <= cy + 1; j += 1) found.push(...(this.cells.get(`${i},${j}`) ?? []));
    }
    return found;
  }
}

function holdBack(list: Placed[], length: number, width: number): number[] {
  const hold = list.map(() => 0);
  const buses = list.map((v, i) => ({ v, i, hx: Math.cos(v.angle), hy: Math.sin(v.angle) })).filter(({ v }) => v.canBeVehicle && !v.parts);
  // Compare the places they would have without any hold-back, so the order on the road stays the same.
  const free = new Map(buses.map((b) => [b.i, { x: b.v.x + b.hx * b.v.held, y: b.v.y + b.hy * b.v.held }]));
  const grid = new Grid<(typeof buses)[number]>(length * (GAP + MAX_HOLD));
  for (const b of buses) grid.add(free.get(b.i)!.x, free.get(b.i)!.y, b);

  const followers = buses.map((rear) => {
    const at = free.get(rear.i)!;
    const ahead: { i: number; along: number }[] = [];
    for (const front of grid.near(at.x, at.y)) {
      if (front.i === rear.i || rear.hx * front.hx + rear.hy * front.hy < 0.8) continue;
      const to = free.get(front.i)!;
      const along = (to.x - at.x) * rear.hx + (to.y - at.y) * rear.hy;
      const across = Math.abs((to.x - at.x) * rear.hy - (to.y - at.y) * rear.hx);
      if (across > width * 1.4 || along < 0 || (along === 0 && rear.v.id < front.v.id)) continue;
      ahead.push({ i: front.i, along });
    }
    return { i: rear.i, ahead };
  });
  for (let pass = 0; pass < PASSES; pass += 1) {
    for (const { i, ahead } of followers) {
      for (const front of ahead) hold[i] = Math.max(hold[i], Math.min(MAX_HOLD * length, length * GAP - front.along + hold[front.i]));
    }
  }
  return hold;
}

export function arrangeTraffic(list: Placed[], length: number, width: number): Arranged[] {
  const hold = holdBack(list, length, width);
  const out = list.map((v, i): Arranged => ({
    hold: hold[i], vehicle: false, side: v.canBeVehicle ? { x: Math.sin(v.angle) * width * LANE, y: -Math.cos(v.angle) * width * LANE } : { x: 0, y: 0 },
  }));

  // Vehicles already shown keep their place first, so nothing swaps back and forth.
  const order = list.map((_, i) => i).filter((i) => list[i].canBeVehicle)
    .sort((a, b) => Number(list[b].first) - Number(list[a].first) || Number(list[b].solid) - Number(list[a].solid) || (list[a].id < list[b].id ? -1 : 1));
  const radius = width * DISC;
  const taken = new Grid<{ x: number; y: number }>(radius * 2 * ROOM_TO_GROW);
  for (const i of order) {
    const v = list[i];
    const centres = v.parts ?? [-0.3, 0, 0.3].map((share) => ({ x: Math.cos(v.angle) * length * share, y: Math.sin(v.angle) * length * share }));
    const discs = centres.map((c) => ({ x: v.x + out[i].side.x + c.x, y: v.y + out[i].side.y + c.y }));
    const needed = radius * 2 * (v.solid ? 1 : ROOM_TO_GROW);
    const free = v.first || discs.every((d) => taken.near(d.x, d.y).every((o) => Math.hypot(o.x - d.x, o.y - d.y) >= needed));
    if (!free) continue;
    out[i].vehicle = true;
    for (const d of discs) taken.add(d.x, d.y, d);
  }
  return out;
}

/** Picks dots that keep `spacing` pixels from each other and from the vehicles, so the map stays readable. */
export function spreadDots(
  dots: { id: string; x: number; y: number; shown: boolean; first: boolean }[], spacing: number, vehicles: { x: number; y: number }[],
): boolean[] {
  const taken = new Grid<{ x: number; y: number }>(spacing * ROOM_TO_GROW);
  for (const v of vehicles) taken.add(v.x, v.y, v);
  const keep = dots.map(() => false);
  // By id, which says nothing about crowding, so the dots shown are a fair sample. Dots already shown stay.
  const order = dots.map((_, i) => i).sort((a, b) =>
    Number(dots[b].first) - Number(dots[a].first) || Number(dots[b].shown) - Number(dots[a].shown) || (dots[a].id < dots[b].id ? -1 : 1));
  for (const i of order) {
    const d = dots[i];
    const needed = d.shown ? spacing : spacing * ROOM_TO_GROW;
    if (!d.first && taken.near(d.x, d.y).some((o) => Math.hypot(o.x - d.x, o.y - d.y) < needed)) continue;
    keep[i] = true;
    taken.add(d.x, d.y, d);
  }
  return keep;
}
