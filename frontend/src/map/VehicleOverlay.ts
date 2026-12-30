import type { Map as MapLibreMap } from 'maplibre-gl';
import type { CrowdLevel, TransportMode } from '../types/commutepulse';
import { crowdStep, painted, rankLoads, type Ranking } from './crowdColor';
import type { CrowdValue, MapBus, MapLive, MapTrain, PickedVehicle } from './mapTypes';
import { arrangeTraffic, spreadDots, type Placed } from './traffic';
import { carSprite, carWidth, dotSprite, glowSprite, labelSprite, type CarPart } from './vehicleSprites';

/** Zoom at which dots turn into vehicles. */
export const VEHICLE_ZOOM: Record<TransportMode, number> = { bus: 13, metro: 12.7, suburban_train: 12.5 };
/** Vehicle (or coach) length in pixels by zoom. Larger than life when far out, so it stays readable. */
const CAR_LENGTH: Record<TransportMode, [number, number][]> = {
  bus: [[13, 24], [14, 34], [15, 48], [16, 66], [17, 90], [19, 170]],
  metro: [[10, 13], [12, 18], [14, 30], [15, 40], [16, 56], [17, 80], [19, 150]],
  suburban_train: [[10, 12], [12, 17], [14, 28], [15, 38], [16, 54], [17, 78], [19, 150]],
};
const COACHES: Record<TransportMode, number> = { bus: 1, metro: 4, suburban_train: 6 };
const FRAME_MS = 1000 / 40;
const SETTLE_MS = 900;   // a new GPS report is blended in over about this long
const TILE = 512;
const METRE = 1 / (40_075_017 * Math.cos((13.05 * Math.PI) / 180));   // one metre in map units, at Chennai
const REJOIN = 80 * METRE;      // a bus drawn this close to its new road simply drives on from there
const MAX_CATCH_UP = 1500 * METRE;

interface Pos {
  x: number;
  y: number;
}

/** A line in map units (0 to 1 across the world) with the distance along it. */
interface Rail {
  xs: Float64Array;
  ys: Float64Array;
  along: Float64Array;
}

interface Item {
  id: string;
  crowd: CrowdValue;
  rail: Rail;
  bus?: MapBus;
  train?: MapTrain;
  seenAt: number;
  /** Difference between where it was drawn and where the new report puts it; fades to zero. */
  shift: Pos;
  shiftFrom: number;
  drawn?: Pos;
  angle: number | null;
  /** Buses: map units along the rail, moved on every frame, never backwards. */
  s: number;
  /** Map units held back so it does not touch the bus in front. */
  lag: number;
  /** 1 when drawn as a vehicle, 0 as a dot because there is no free room; fades between the two. */
  body: number | null;
  /** How visible its dot is; a bus without room for a dot fades out until you zoom in. */
  dot: number | null;
}

const mercatorX = (lon: number) => (lon + 180) / 360;
const mercatorY = (lat: number) => (1 - Math.asinh(Math.tan((lat * Math.PI) / 180)) / Math.PI) / 2;

function toRail(points: ArrayLike<number>[]): Rail {
  const xs = Float64Array.from(points, (p) => mercatorX(p[0]));
  const ys = Float64Array.from(points, (p) => mercatorY(p[1]));
  const along = new Float64Array(xs.length);
  for (let i = 1; i < xs.length; i += 1) along[i] = along[i - 1] + Math.hypot(xs[i] - xs[i - 1], ys[i] - ys[i - 1]);
  return { xs, ys, along };
}

/** Index of the piece that contains `value` in a rising list. */
function pieceAt(list: ArrayLike<number>, value: number): number {
  let lo = 0;
  let hi = list.length - 1;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (list[mid] <= value) lo = mid;
    else hi = mid;
  }
  return lo;
}

function pointAt(rail: Rail, s: number): Pos & { angle: number | null } {
  const last = rail.along.length - 1;
  const i = Math.min(pieceAt(rail.along, s), Math.max(0, last - 1));
  const j = Math.min(i + 1, last);
  const size = rail.along[j] - rail.along[i];
  const share = size > 0 ? Math.min(1, Math.max(0, (s - rail.along[i]) / size)) : 0;
  const dx = rail.xs[j] - rail.xs[i];
  const dy = rail.ys[j] - rail.ys[i];
  return { x: rail.xs[i] + dx * share, y: rail.ys[i] + dy * share, angle: size > 0 ? Math.atan2(dy, dx) : null };
}

/** Closest point of a rail: how far along it is, and how far away. */
function nearest(rail: Rail, p: Pos): { s: number; gap: number } {
  const best = { s: 0, gap: Infinity };
  for (let i = 1; i < rail.xs.length; i += 1) {
    const dx = rail.xs[i] - rail.xs[i - 1];
    const dy = rail.ys[i] - rail.ys[i - 1];
    const size = dx * dx + dy * dy;
    const share = size > 0 ? Math.min(1, Math.max(0, ((p.x - rail.xs[i - 1]) * dx + (p.y - rail.ys[i - 1]) * dy) / size)) : 0;
    const gap = Math.hypot(rail.xs[i - 1] + dx * share - p.x, rail.ys[i - 1] + dy * share - p.y);
    if (gap < best.gap) {
      best.gap = gap;
      best.s = rail.along[i - 1] + (rail.along[i] - rail.along[i - 1]) * share;
    }
  }
  return best;
}

const clamp = (value: number, low: number, high: number) => Math.min(high, Math.max(low, value));

export function matchesSelectedService(
  routeUid: string | null,
  serviceCode: string | null,
  selectedRouteUid: string | null,
  selectedServiceCode: string | null,
): boolean {
  if (!selectedRouteUid && !selectedServiceCode) return true;
  return (
    (selectedRouteUid !== null && routeUid === selectedRouteUid)
    || (selectedServiceCode !== null && serviceCode === selectedServiceCode)
  );
}

function byZoom(stops: [number, number][], zoom: number): number {
  if (zoom <= stops[0][0]) return stops[0][1];
  for (let i = 1; i < stops.length; i += 1) {
    const [z, value] = stops[i];
    if (zoom <= z) {
      const [z0, v0] = stops[i - 1];
      return v0 + ((value - v0) * (zoom - z0)) / (z - z0);
    }
  }
  return stops[stops.length - 1][1];
}

/** A vehicle inside the view, in screen pixels. */
interface Seen {
  item: Item;
  x: number;
  y: number;
  angle: number | null;
  step: number;
  s: number;
  parked: boolean;
  /** Shift into its own lane. */
  side?: Pos;
}

/**
 * Draws every moving vehicle on a canvas over the map, many times a second.
 * Buses drive on along their route from their last GPS report; trains follow their timetable.
 */
export class VehicleOverlay {
  private readonly ctx: CanvasRenderingContext2D;
  private items = new Map<string, Item>();
  private mode: TransportMode = 'bus';
  private clockShift = 0;   // server clock (plus forecast horizon) minus this device's clock, in ms
  private frame = 0;
  private lastDraw = 0;
  private lastTick = performance.now();
  private selected: string | null = null;
  private hidden = new Set<CrowdLevel>();
  private selectedRouteUid: string | null = null;
  private selectedServiceCode: string | null = null;
  private selectedRouteUids: string[] = [];
  private selectedServiceCodes: string[] = [];
  private compare = false;
  /** Set while colours compare vehicles with each other. */
  ranking: Ranking | null = null;
  private showGlow = true;
  private showVehicles = true;

  constructor(private readonly map: MapLibreMap, private readonly canvas: HTMLCanvasElement) {
    this.ctx = canvas.getContext('2d')!;
    const loop = (time: number) => {
      this.frame = requestAnimationFrame(loop);
      if (document.hidden || (!map.isMoving() && time - this.lastDraw < FRAME_MS)) return;
      this.lastDraw = time;
      this.draw();
    };
    this.frame = requestAnimationFrame(loop);
  }

  destroy() {
    cancelAnimationFrame(this.frame);
    this.items.clear();
  }

  setOptions(options: { hidden: Set<CrowdLevel>; glow: boolean; vehicles: boolean; selected: string | null; compare: boolean }) {
    this.hidden = options.hidden;
    this.showGlow = options.glow;
    this.showVehicles = options.vehicles;
    this.selected = options.selected;
    this.compare = options.compare;
    this.rank();
  }

  setServiceFilter(routeUid: string | null, serviceCode: string | null) {
    this.selectedRouteUid = routeUid?.trim() || null;
    this.selectedServiceCode = serviceCode?.trim() || null;
  }

  setJourneyFilter(routeUids: string[] = [], serviceCodes: string[] = []) {
    this.selectedRouteUids = routeUids.filter(Boolean);
    this.selectedServiceCodes = serviceCodes.filter(Boolean);
  }

  clear() {
    this.items.clear();
  }

  setLive(live: MapLive) {
    const sameMode = live.mode === this.mode;
    this.mode = live.mode;
    const matchesSelected = (routeUid: string | null, code: string | null) => {
      if (this.selectedRouteUids.length || this.selectedServiceCodes.length) {
        return (
          (routeUid !== null && this.selectedRouteUids.includes(routeUid))
          || (code !== null && this.selectedServiceCodes.includes(code))
        );
      }
      return matchesSelectedService(routeUid, code, this.selectedRouteUid, this.selectedServiceCode);
    };
    // Only trains move ahead with the forecast; nobody knows where a bus will be in an hour.
    this.clockShift = (live.mode === 'bus' ? live.server_time : live.shown_time) * 1000 - Date.now();
    const next = new Map<string, Item>();
    for (const bus of live.vehicles) {
      if (!matchesSelected(bus.route_uid, bus.code)) continue;
      const old = sameMode ? this.items.get(bus.id) : undefined;
      const seenAt = Date.parse(bus.seen_at);
      if (old && old.seenAt === seenAt) {
        next.set(bus.id, { ...old, bus, crowd: bus });
        continue;
      }
      const item: Item = {
        id: bus.id, crowd: bus, rail: toRail(bus.path), bus, seenAt, shift: { x: 0, y: 0 }, shiftFrom: performance.now(),
        angle: bus.bearing === null ? null : ((bus.bearing - 90) * Math.PI) / 180, s: 0, lag: old?.lag ?? 0, body: old?.body ?? null, dot: old?.dot ?? null,
      };
      const target = this.busTarget(item, Date.now() + this.clockShift);
      item.s = bus.on_road || bus.parked ? target : 0;
      if (old?.drawn) {
        const join = nearest(item.rail, old.drawn);
        if (join.gap < REJOIN && Math.abs(target - join.s) < MAX_CATCH_UP) item.s = join.s;
        const now = pointAt(item.rail, item.s);
        const shift = { x: old.drawn.x - now.x, y: old.drawn.y - now.y };
        if (Math.hypot(shift.x, shift.y) < 5e-5) item.shift = shift;   // about 2 km; further than that it simply jumps
        item.angle = old.angle ?? item.angle;
      }
      next.set(bus.id, item);
    }
    for (const train of live.trains) {
      if (!matchesSelected(train.route_uid, train.code)) continue;
      const old = sameMode ? this.items.get(train.id) : undefined;
      next.set(train.id, {
        id: train.id, crowd: train.legs[0], rail: old?.rail ?? toRail(train.track), train, seenAt: 0,
        shift: { x: 0, y: 0 }, shiftFrom: 0, angle: null, s: 0, lag: 0, body: old?.body ?? null, dot: 1,
      });
    }
    this.items = next;
    this.rank();
  }

  private rank() {
    const now = Date.now() + this.clockShift;
    const running = [...this.items.values()].filter((item) => this.running(item, now));
    this.ranking = this.compare && running.length > 0 ? rankLoads(running.map((item) => this.crowdNow(item, now).pct)) : null;
  }

  private paintedNow(item: Item, now: number): CrowdValue {
    return painted(this.crowdNow(item, now), this.ranking);
  }

  /** Vehicles of each crowd level that are running at the shown time. */
  counts(): Record<CrowdLevel, number> {
    const out: Record<CrowdLevel, number> = { low: 0, moderate: 0, high: 0, very_high: 0 };
    const now = Date.now() + this.clockShift;
    this.rank();
    for (const item of this.items.values()) if (this.running(item, now)) out[this.paintedNow(item, now).level] += 1;
    return out;
  }

  pick(x: number, y: number): PickedVehicle | null {
    if (!this.showVehicles) return null;
    const reach = Math.max(13, this.map.getZoom() > VEHICLE_ZOOM[this.mode] ? byZoom(CAR_LENGTH[this.mode], this.map.getZoom()) * 0.6 : 13);
    const view = this.view();
    const now = Date.now() + this.clockShift;
    let best: { item: Item; gap: number } | null = null;
    for (const item of this.items.values()) {
      if (!item.drawn || Math.max(item.dot ?? 1, item.body ?? 0) < 0.5 || !this.running(item, now) || this.hidden.has(this.paintedNow(item, now).level)) continue;
      const gap = Math.min(...this.bodyPoints(item, now, view).map((p) => Math.hypot(view.x(p.x) - x, view.y(p.y) - y)));
      if (gap < reach && (!best || gap < best.gap)) best = { item, gap };
    }
    return best && this.describe(best.item, now);
  }

  /** Points that can be tapped: the middle of a bus or dot, or every coach of a train. */
  private bodyPoints(item: Item, now: number, view: ReturnType<VehicleOverlay['view']>, at = this.alongNow(item, now)): Pos[] {
    if (!item.train || view.zoom < VEHICLE_ZOOM[this.mode]) return [item.drawn!];
    const { along } = item.rail;
    const spacing = byZoom(CAR_LENGTH[this.mode], view.zoom) / view.world;
    const coaches = COACHES[this.mode];
    return Array.from({ length: coaches }, (_, i) => {
      const s = at + (i - (coaches - 1) / 2) * spacing;
      return pointAt(item.rail, Math.min(along[along.length - 1], Math.max(0, s)));
    });
  }

  /** Fresh details of a vehicle picked earlier, or null once it has left the map. */
  details(id: string): PickedVehicle | null {
    const item = this.items.get(id);
    const now = Date.now() + this.clockShift;
    return item && this.running(item, now) ? this.describe(item, now) : null;
  }

  private describe(item: Item, now: number): PickedVehicle {
    const crowd = this.crowdNow(item, now);
    const rank = this.ranking ? painted(crowd, this.ranking) : null;
    if (item.train) {
      const { train } = item;
      return {
        id: item.id, mode: this.mode, routeUid: train.route_uid, code: train.code, pct: crowd.pct, level: crowd.level,
        title: this.mode === 'metro' ? `Metro ${train.name}` : `Train ${train.code} · ${train.name}`,
        detail: `${train.from} to ${train.towards}`, next: this.legNow(train, now).next, seenAt: null, rank,
      };
    }
    const bus = item.bus!;
    return {
      id: item.id, mode: 'bus', routeUid: bus.route_uid, code: bus.code ?? '', pct: crowd.pct, level: crowd.level,
      title: bus.code ? `Bus ${bus.code}` : 'MTC bus', detail: bus.name ?? 'Route not reported by this bus', next: null, seenAt: bus.seen_at, rank,
    };
  }

  private legNow(train: MapTrain, now: number) {
    return train.legs.find((leg) => now / 1000 < leg.until) ?? train.legs[train.legs.length - 1];
  }

  private crowdNow(item: Item, now: number): CrowdValue {
    return item.train ? this.legNow(item.train, now) : item.crowd;
  }

  private running(item: Item, now: number): boolean {
    if (!item.train) return true;
    const { track } = item.train;
    return now / 1000 >= track[0][2] - 20 && now / 1000 <= track[track.length - 1][2] + 20;
  }

  /** How far along its line the vehicle is now. */
  private alongNow(item: Item, now: number): number {
    const { along } = item.rail;
    if (item.train) {
      const { track } = item.train;
      const t = now / 1000;
      let lo = 0;
      let hi = track.length - 1;
      while (hi - lo > 1) {
        const mid = (lo + hi) >> 1;
        if (track[mid][2] <= t) lo = mid;
        else hi = mid;
      }
      const span = track[hi][2] - track[lo][2];
      const share = span > 0 ? Math.min(1, Math.max(0, (t - track[lo][2]) / span)) : 1;
      return along[lo] + (along[hi] - along[lo]) * share;
    }
    return item.s;
  }

  /** Where a bus should be by now: its last report plus the distance driven since, as far as the known road goes. */
  private busTarget(item: Item, now: number): number {
    const bus = item.bus!;
    const end = item.rail.along[item.rail.along.length - 1];
    if (bus.parked) return Math.min(end, bus.start * METRE);
    return bus.on_road ? Math.min(end, (bus.start + (bus.speed * Math.max(0, now - item.seenAt)) / 1000) * METRE) : end;
  }

  /** Moves a bus on by one frame. It speeds up or slows down to meet its target, but never reverses. */
  private drive(item: Item, now: number, seconds: number) {
    const bus = item.bus!;
    if (bus.parked) return;
    const target = this.busTarget(item, now);
    if (seconds > 2 && bus.on_road) {   // the page was in the background
      item.s = Math.max(item.s, target);
      return;
    }
    const pace = bus.speed * METRE;
    const rate = bus.on_road ? clamp(pace + (target - item.s) / 20, pace * 0.3, pace * 3) : pace;
    item.s = Math.min(item.rail.along[item.rail.along.length - 1], item.s + rate * Math.min(seconds, 2));
  }

  /** World to screen. The map is always flat and north up, so this is a plain scale and shift. */
  private view() {
    const zoom = this.map.getZoom();
    const center = this.map.getCenter();
    const world = TILE * 2 ** zoom;
    const cx = mercatorX(center.lng);
    const cy = mercatorY(center.lat);
    const w = this.canvas.clientWidth;
    const h = this.canvas.clientHeight;
    return { zoom, world, w, h, x: (v: number) => (v - cx) * world + w / 2, y: (v: number) => (v - cy) * world + h / 2 };
  }

  private draw() {
    const { ctx, canvas, mode } = this;
    const scale = Math.min(2, window.devicePixelRatio || 1);
    const view = this.view();
    if (canvas.width !== Math.round(view.w * scale) || canvas.height !== Math.round(view.h * scale)) {
      canvas.width = Math.round(view.w * scale);
      canvas.height = Math.round(view.h * scale);
    }
    ctx.setTransform(scale, 0, 0, scale, 0, 0);
    ctx.clearRect(0, 0, view.w, view.h);
    if (!this.showVehicles && !this.showGlow) return;

    const now = Date.now() + this.clockShift;
    const tick = performance.now();
    const switchZoom = VEHICLE_ZOOM[mode];
    const asVehicles = Math.min(1, Math.max(0, (view.zoom - switchZoom + 0.35) / 0.35));   // cross-fade
    const carLength = byZoom(CAR_LENGTH[mode], view.zoom);
    const margin = mode === 'bus' ? 80 : carLength * COACHES[mode] + 80;

    const seconds = Math.max(0, (tick - this.lastTick) / 1000);
    this.lastTick = tick;
    const visible: Seen[] = [];
    for (const item of this.items.values()) {
      if (!this.running(item, now)) continue;
      if (item.bus) this.drive(item, now, seconds);
      const crowd = this.paintedNow(item, now);
      const s = this.alongNow(item, now);
      const at = pointAt(item.rail, Math.max(0, s - item.lag));
      const fade = Math.exp(-(tick - item.shiftFrom) / (SETTLE_MS / 3));
      item.drawn = { x: at.x + item.shift.x * fade, y: at.y + item.shift.y * fade };
      if (this.hidden.has(crowd.level)) continue;
      const x = view.x(item.drawn.x);
      const y = view.y(item.drawn.y);
      if (x < -margin || y < -margin || x > view.w + margin || y > view.h + margin) continue;
      const parked = Boolean(item.bus?.parked);
      const heading = item.train || !parked ? (at.angle ?? item.angle) : item.angle;
      if (heading !== null) {   // turn into bends instead of snapping round
        const turn = item.angle === null || item.train ? 0 : Math.atan2(Math.sin(heading - item.angle), Math.cos(heading - item.angle));
        item.angle = item.angle === null || item.train ? heading : item.angle + turn * (1 - Math.exp(-seconds / 0.25));
      }
      visible.push({ item, x, y, angle: item.angle, step: crowdStep(crowd.pct), s, parked });
    }

    if (asVehicles > 0) this.arrange(visible, view, carLength, asVehicles, seconds);
    if (mode === 'bus') this.thinOut(visible, view.zoom, asVehicles, seconds);
    visible.sort((a, b) => a.y - b.y);   // nearer vehicles overlap those behind

    if (this.showGlow) {   // kept faint: the vehicles carry the colour, the glow only hints at busy areas
      const far = mode === 'bus' ? byZoom([[9, 18], [11, 28], [13, 48], [15, 72], [17, 110]], view.zoom) : byZoom([[9, 32], [12, 48], [15, 80], [17, 120]], view.zoom);
      ctx.globalAlpha = mode === 'bus' ? 0.03 : 0.08;
      for (const v of visible) if (!v.parked && ((v.item.dot ?? 1) > 0.5 || (v.item.body ?? 0) > 0.5)) ctx.drawImage(glowSprite(v.step), v.x - far / 2, v.y - far / 2, far, far);
      ctx.globalAlpha = 1;
    }
    if (!this.showVehicles) return;

    const radius = mode === 'bus' ? byZoom([[9, 4.2], [11, 6], [12.5, 7], [13, 5.5]], view.zoom) : byZoom([[8, 5], [11, 7.5], [12.5, 9.5]], view.zoom);
    for (const v of visible) {
      const alpha = (1 - asVehicles * (v.item.body ?? 1)) * (v.item.dot ?? 1);
      if (alpha <= 0.02) continue;
      ctx.globalAlpha = alpha * (v.parked ? 0.75 : 1);
      const dot = dotSprite(v.step, v.parked ? radius * 0.75 : radius, !v.parked && view.zoom > (mode === 'bus' ? 10.8 : 9) ? v.angle : null, scale);
      ctx.drawImage(dot.image, v.x - dot.size / 2, v.y - dot.size / 2, dot.size, dot.size);
    }
    if (asVehicles > 0) {
      for (const v of visible) {
        const alpha = asVehicles * (v.item.body ?? 1);
        if (alpha <= 0.02) continue;
        ctx.globalAlpha = alpha;
        this.drawVehicle(v, view, carLength, scale);
      }
      this.drawLabels(visible, view.zoom, carLength, scale);
    }
    ctx.globalAlpha = 1;

    const picked = visible.find((v) => v.item.id === this.selected);
    if (picked) {
      const pulse = (tick % 1600) / 1600;
      const r = Math.max(14, asVehicles > 0 ? carLength * 0.62 : 12);
      ctx.lineWidth = 3;
      ctx.strokeStyle = '#141619';
      ctx.beginPath();
      ctx.arc(picked.x, picked.y, r, 0, Math.PI * 2);
      ctx.stroke();
      ctx.strokeStyle = `rgba(250,204,21,${1 - pulse})`;
      ctx.beginPath();
      ctx.arc(picked.x, picked.y, r + pulse * 18, 0, Math.PI * 2);
      ctx.stroke();
    }
  }

  /** Zoomed out, every bus is a dot. Between vehicles, only as many dots as fit neatly; zooming in brings out the rest. */
  private thinOut(visible: Seen[], zoom: number, asVehicles: number, seconds: number) {
    const isBody = (v: Seen) => asVehicles > 0.5 && (v.item.body ?? 0) > 0.5;
    const dots = visible.filter((v) => !isBody(v));
    const keep = asVehicles === 0 ? [] : spreadDots(
      dots.map((v) => ({ id: v.item.id, x: v.x, y: v.y, shown: (v.item.dot ?? 0) > 0.5, first: v.item.id === this.selected })),
      byZoom([[13, 34], [16, 26]], zoom), visible.filter(isBody),
    );
    dots.forEach((v, i) => {
      const goal = keep[i] || asVehicles === 0 ? 1 : 0;
      v.item.dot = v.item.dot === null ? goal : v.item.dot + (goal - v.item.dot) * (1 - Math.exp(-Math.min(seconds, 1) / 0.2));
    });
  }

  /** Keeps vehicles from touching: a lane per direction, a gap to the one in front, and a dot where there is no room. */
  private arrange(visible: Seen[], view: ReturnType<VehicleOverlay['view']>, length: number, asVehicles: number, seconds: number) {
    const width = carWidth(this.mode, length);
    const placed: Placed[] = visible.map((v) => ({
      id: v.item.id, x: v.x, y: v.y, angle: v.angle ?? 0, held: v.item.lag * view.world, solid: (v.item.body ?? 0) > 0.5,
      canBeVehicle: !v.parked, first: v.item.id === this.selected,
      // A train is long and bent, so it is checked coach by coach.
      parts: v.item.train ? this.bodyPoints(v.item, 0, view, v.s).map((p) => ({ x: view.x(p.x) - v.x, y: view.y(p.y) - v.y })) : null,
    }));
    const result = arrangeTraffic(placed, length, width);
    visible.forEach((v, i) => {
      const { hold, vehicle, side } = result[i];
      const ease = (time: number) => 1 - Math.exp(-Math.min(seconds, 1) / time);
      if (v.item.bus) v.item.lag += (hold / view.world - v.item.lag) * ease(0.7);
      const goal = vehicle ? 1 : 0;
      v.item.body = v.item.body === null ? goal : v.item.body + (goal - v.item.body) * ease(0.18);
      v.side = { x: side.x * asVehicles, y: side.y * asVehicles };
      v.x += v.side.x;
      v.y += v.side.y;
    });
  }

  /** Route numbers and destinations, left out where they would cover another label or vehicle. */
  private drawLabels(visible: Seen[], zoom: number, length: number, scale: number) {
    const from = this.mode === 'bus' ? 14 : 13;
    if (zoom <= from) return;
    const boxes: [number, number, number, number][] = [];
    const bodies = visible.filter((v) => (v.item.body ?? 1) > 0.5);
    const reach = length * 0.5;
    for (const v of [...bodies].sort((a, b) => (a.item.id < b.item.id ? -1 : 1))) {
      const text = v.item.bus ? v.item.bus.code : this.mode === 'metro' ? `to ${v.item.train!.towards}` : v.item.train!.code;
      if (!text) continue;
      const label = labelSprite(text, v.step, scale);
      const x = v.x - label.width / 2;
      const y = v.y + Math.abs(Math.sin(v.angle ?? 0)) * reach + 9;
      const covered = boxes.some(([l, t, r, b]) => x < r && x + label.width > l && y < b && y + label.height > t)
        || bodies.some((o) => o !== v && Math.abs(o.x - v.x) < label.width / 2 + reach * 0.6 && Math.abs(o.y - y - 9) < 9 + reach * 0.6);
      if (covered) continue;
      boxes.push([x, y, x + label.width, y + label.height]);
      this.ctx.globalAlpha = Math.min(1, (zoom - from) * 3);
      this.ctx.drawImage(label.image, x, y, label.width, label.height);
    }
  }

  private drawVehicle(
    v: Seen,
    view: ReturnType<VehicleOverlay['view']>, length: number, scale: number,
  ) {
    const put = (part: CarPart, x: number, y: number, angle: number) => {
      const sprite = carSprite(this.mode, part, v.step, v.item.train?.color ?? '', length, angle, scale);
      this.ctx.drawImage(sprite.image, x - sprite.size / 2, y - sprite.size / 2, sprite.size, sprite.size);
    };
    if (!v.item.train) {
      put('bus', v.x, v.y, v.angle ?? 0);
      return;
    }
    // Every coach sits on the track behind the one in front, so the train bends through curves.
    const coaches = COACHES[this.mode];
    const spacing = (length * 1.04) / view.world;
    const { rail } = v.item;
    const end = rail.along[rail.along.length - 1];
    const front = Math.min(end, Math.max(v.s + (coaches * spacing) / 2, Math.min(end, coaches * spacing)));
    for (let i = coaches - 1; i >= 0; i -= 1) {
      const s = front - (i + 0.5) * spacing;
      if (s < 0) continue;
      const head = pointAt(rail, Math.min(end, s + spacing / 2));
      const back = pointAt(rail, Math.max(0, s - spacing / 2));
      const angle = Math.atan2(head.y - back.y, head.x - back.x);
      const { x: sx, y: sy } = v.side ?? { x: 0, y: 0 };
      put(i === 0 ? 'nose' : i === coaches - 1 ? 'tail' : 'coach', view.x((head.x + back.x) / 2) + sx, view.y((head.y + back.y) / 2) + sy, angle);
    }
  }
}
