import type { TransportMode } from '../types/commutepulse';
import { crowdColor, mix } from './crowdColor';

/**
 * Vehicles are drawn in code, not loaded as pictures. A vehicle is a stack of thin slices, each one pixel higher
 * than the last, which looks solid from any heading. The body is always the crowd colour.
 */
export type CarPart = 'bus' | 'nose' | 'coach' | 'tail';

const HEADINGS = 72;
const MAX_SPRITES = 2400;
const WIDTH_SHARE: Record<TransportMode, number> = { bus: 0.37, metro: 0.4, suburban_train: 0.42 };

const cache = new Map<string, HTMLCanvasElement>();

function remember(key: string, build: () => HTMLCanvasElement): HTMLCanvasElement {
  const known = cache.get(key);
  if (known) return known;
  if (cache.size > MAX_SPRITES) cache.clear();
  const made = build();
  cache.set(key, made);
  return made;
}

function newCanvas(size: number, scale: number): [HTMLCanvasElement, CanvasRenderingContext2D] {
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = Math.ceil(size * scale);
  const ctx = canvas.getContext('2d')!;
  ctx.scale(scale, scale);
  return [canvas, ctx];
}

/** Body outline seen from above, pointing right. Train noses are rounded off. */
function outline(ctx: CanvasRenderingContext2D, part: CarPart, length: number, width: number, inset = 0) {
  const x = -length / 2 + inset;
  const y = -width / 2 + inset;
  const w = length - 2 * inset;
  const h = width - 2 * inset;
  const blunt = Math.min(h * 0.18, 4);
  const round = h * 0.5;
  const front = part === 'nose' ? round : part === 'bus' ? h * 0.26 : blunt;
  const back = part === 'tail' ? round : blunt;
  ctx.beginPath();
  ctx.roundRect(x, y, w, h, [back, front, front, back]);
}

function roof(ctx: CanvasRenderingContext2D, mode: TransportMode, part: CarPart, length: number, width: number, body: string, stripe: string) {
  outline(ctx, part, length, width, width * 0.06);
  ctx.fillStyle = mix(body, '#ffffff', 0.12);
  ctx.fill();
  ctx.strokeStyle = 'rgba(255,255,255,0.75)';
  ctx.lineWidth = Math.max(0.6, width * 0.06);
  ctx.stroke();
  if (length < 22) return;

  if (mode === 'bus') {
    ctx.fillStyle = 'rgba(20,22,25,0.78)';   // windscreen
    ctx.beginPath();
    ctx.roundRect(length * 0.4, -width * 0.34, length * 0.06, width * 0.68, 1);
    ctx.fill();
    ctx.fillStyle = 'rgba(255,255,255,0.72)';   // roof unit
    ctx.beginPath();
    ctx.roundRect(-length * 0.32, -width * 0.22, length * 0.2, width * 0.44, 1.5);
    ctx.fill();
  } else {
    ctx.fillStyle = stripe;   // line colour runs along the roof of a train
    ctx.fillRect(-length * 0.42, -width * 0.07, length * 0.84, width * 0.14);
    ctx.fillStyle = 'rgba(20,22,25,0.45)';
    for (const at of [-0.26, 0.2]) ctx.fillRect(length * at, -width * 0.24, length * 0.08, width * 0.48);
    if (part === 'nose') {
      ctx.fillStyle = 'rgba(20,22,25,0.8)';
      ctx.beginPath();
      ctx.ellipse(length * 0.37, 0, length * 0.05, width * 0.26, 0, 0, Math.PI * 2);
      ctx.fill();
    }
  }
  if (part === 'bus' || part === 'nose') {   // heading arrow
    const tip = length * (part === 'bus' ? 0.26 : 0.24);
    ctx.fillStyle = '#ffffff';
    ctx.beginPath();
    ctx.moveTo(tip, 0);
    ctx.lineTo(tip - width * 0.42, -width * 0.24);
    ctx.lineTo(tip - width * 0.42, width * 0.24);
    ctx.fill();
  }
}

/** Drawn width of a vehicle of this length. */
export const carWidth = (mode: TransportMode, length: number) => Math.max(mode === 'bus' ? 7 : 11, length * WIDTH_SHARE[mode]);

/** A vehicle (or one coach) of the given length in pixels, turned to `angle` radians. Draw it centred. */
export function carSprite(
  mode: TransportMode, part: CarPart, step: number, stripe: string, lengthPx: number, angle: number, scale: number,
): { image: HTMLCanvasElement; size: number } {
  const length = lengthPx < 40 ? Math.round(lengthPx) : Math.round(lengthPx / 3) * 3;
  const turn = ((Math.round((angle / (Math.PI * 2)) * HEADINGS) % HEADINGS) + HEADINGS) % HEADINGS;
  const width = carWidth(mode, length);
  const height = Math.max(2, Math.round(width * 0.48));
  const size = Math.ceil(length + height * 2 + 8);
  const image = remember(`${mode}|${part}|${step}|${stripe}|${length}|${turn}|${scale}`, () => {
    const [canvas, ctx] = newCanvas(size, scale);
    const body = crowdColor(step);
    const heading = (turn / HEADINGS) * Math.PI * 2;
    const slice = (lift: number, draw: () => void) => {
      ctx.save();
      ctx.translate(size / 2, size / 2 + height / 2 - lift);
      ctx.rotate(heading);
      draw();
      ctx.restore();
    };
    slice(-1.5, () => {
      ctx.shadowColor = 'rgba(20,22,25,0.35)';
      ctx.shadowBlur = 4 * scale;
      outline(ctx, part, length, width);
      ctx.fillStyle = 'rgba(20,22,25,0.25)';
      ctx.fill();
    });
    for (let z = 0; z < height; z += 1) {
      const share = z / height;
      const glass = height >= 6 && share > 0.42 && share < 0.82;   // too small to show windows otherwise
      slice(z, () => {
        outline(ctx, part, length, width);
        ctx.fillStyle = glass ? '#27303b' : mix(body, '#141619', share < 0.42 ? 0.24 : 0.1);
        ctx.fill();
      });
    }
    slice(height, () => {
      outline(ctx, part, length, width);
      ctx.fillStyle = body;
      ctx.fill();
      roof(ctx, mode, part, length, width, body, stripe);
    });
    return canvas;
  });
  return { image, size };
}

/** Small ringed dot with a heading tick, for the zoomed-out view. */
export function dotSprite(step: number, radius: number, angle: number | null, scale: number): { image: HTMLCanvasElement; size: number } {
  const r = Math.round(radius * 2) / 2;
  const turn = angle === null ? -1 : ((Math.round((angle / (Math.PI * 2)) * 24) % 24) + 24) % 24;
  const size = Math.ceil(r * 4 + 4);
  const image = remember(`dot|${step}|${r}|${turn}|${scale}`, () => {
    const [canvas, ctx] = newCanvas(size, scale);
    const color = crowdColor(step);
    ctx.translate(size / 2, size / 2);
    if (turn >= 0) {
      ctx.save();
      ctx.rotate((turn / 24) * Math.PI * 2);
      ctx.fillStyle = mix(color, '#141619', 0.3);
      ctx.beginPath();
      ctx.moveTo(r * 1.95, 0);
      ctx.lineTo(r * 1.05, -r * 0.62);
      ctx.lineTo(r * 1.05, r * 0.62);
      ctx.fill();
      ctx.restore();
    }
    ctx.beginPath();
    ctx.arc(0, 0, r, 0, Math.PI * 2);
    ctx.fillStyle = color;
    ctx.fill();
    ctx.lineWidth = Math.max(1, r * 0.34);
    ctx.strokeStyle = '#ffffff';
    ctx.stroke();
    return canvas;
  });
  return { image, size };
}

/** Soft disc in the crowd colour. Many of them together form the heatmap. */
export function glowSprite(step: number): HTMLCanvasElement {
  return remember(`glow|${step}`, () => {
    const [canvas, ctx] = newCanvas(96, 1);
    const color = crowdColor(step);
    const fade = ctx.createRadialGradient(48, 48, 2, 48, 48, 48);
    fade.addColorStop(0, `${color}ff`);
    fade.addColorStop(0.35, `${color}99`);
    fade.addColorStop(0.7, `${color}33`);
    fade.addColorStop(1, `${color}00`);
    ctx.fillStyle = fade;
    ctx.fillRect(0, 0, 96, 96);
    return canvas;
  });
}

/** Route number under a vehicle, in a darker shade of its crowd colour. */
export function labelSprite(text: string, step: number, scale: number): { image: HTMLCanvasElement; width: number; height: number } {
  const width = text.length * 8 + 14;
  const image = remember(`label|${text}|${step}|${scale}`, () => {
    const canvas = document.createElement('canvas');
    canvas.width = Math.ceil(width * scale);
    canvas.height = Math.ceil(18 * scale);
    const ctx = canvas.getContext('2d')!;
    ctx.scale(scale, scale);
    ctx.font = '700 12px "DM Sans Variable", "DM Sans", sans-serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.lineJoin = 'round';
    ctx.lineWidth = 3.5;
    ctx.strokeStyle = 'rgba(255,255,255,0.95)';
    ctx.strokeText(text, width / 2, 9);
    ctx.fillStyle = mix(crowdColor(step), '#141619', 0.42);
    ctx.fillText(text, width / 2, 9);
    return canvas;
  });
  return { image, width, height: 18 };
}
