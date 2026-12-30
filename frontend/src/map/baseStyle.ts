import type { StyleSpecification } from 'maplibre-gl';

const STYLE_URL = 'https://tiles.openfreemap.org/styles/positron';
const LOAD_TIMEOUT_MS = 6000;

/** Warm paper land and clear blue water, so the crowd colours stand out. */
const TINTS: Record<string, [string, string]> = {
  background: ['background-color', '#F8F4EA'],
  landuse_residential: ['fill-color', '#F3EEE2'],
  park: ['fill-color', '#DFE9D2'],
  landcover_wood: ['fill-color', '#DCE7D0'],
  water: ['fill-color', '#BEE1F3'],
  waterway: ['line-color', '#A9D5EC'],
  building: ['fill-color', '#EAE4D6'],
};

/** Plain background used when the online map cannot be reached. Routes, stops and vehicles still work on it. */
const OFFLINE_STYLE: StyleSpecification = {
  version: 8,
  sources: {},
  layers: [{ id: 'background', type: 'background', paint: { 'background-color': '#F8F4EA' } }],
};

export async function loadBaseStyle(): Promise<{ style: StyleSpecification; online: boolean }> {
  try {
    const response = await fetch(STYLE_URL, { signal: AbortSignal.timeout(LOAD_TIMEOUT_MS) });
    if (!response.ok) throw new Error(String(response.status));
    const style = (await response.json()) as StyleSpecification;
    for (const layer of style.layers) {
      const tint = TINTS[layer.id];
      if (tint) layer.paint = { ...layer.paint, [tint[0]]: tint[1] } as typeof layer.paint;
    }
    return { style, online: true };
  } catch {
    return { style: OFFLINE_STYLE, online: false };
  }
}
