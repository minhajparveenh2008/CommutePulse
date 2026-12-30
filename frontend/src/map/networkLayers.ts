import type { FeatureCollection } from 'geojson';
import type { ExpressionSpecification, GeoJSONSource, Map as MapLibreMap } from 'maplibre-gl';
import type { TransportMode } from '../types/commutepulse';
import { crowdColor, painted, type Ranking } from './crowdColor';
import type { MapLive, MapNetwork } from './mapTypes';

const EMPTY: FeatureCollection = { type: 'FeatureCollection', features: [] };
const FONT = ['Noto Sans Bold'];

const zoomed = (...stops: number[]): ExpressionSpecification => ['interpolate', ['linear'], ['zoom'], ...stops] as ExpressionSpecification;

/** Route lines, crowd glow, stops and extra markers. Labels need the online map's fonts. */
export function addNetworkLayers(map: MapLibreMap, withLabels: boolean) {
  for (const id of ['cp-lines', 'cp-stops', 'cp-extras', 'cp-me']) map.addSource(id, { type: 'geojson', data: EMPTY });

  map.addLayer({
    id: 'cp-heat', type: 'line', source: 'cp-lines', filter: ['has', 'heat'],
    layout: { 'line-cap': 'round', 'line-join': 'round' },
    paint: { 'line-color': ['get', 'heat'], 'line-width': zoomed(8, 8, 11, 16, 14, 30, 17, 56), 'line-blur': zoomed(8, 6, 11, 11, 14, 21, 17, 40), 'line-opacity': 0.1 },
  });
  map.addLayer({
    id: 'cp-line-edge', type: 'line', source: 'cp-lines', filter: ['has', 'heat'],
    layout: { 'line-cap': 'round', 'line-join': 'round' },
    paint: { 'line-color': '#ffffff', 'line-width': zoomed(8, 3, 12, 6.5, 15, 10, 18, 22) },
  });
  map.addLayer({
    id: 'cp-line', type: 'line', source: 'cp-lines', filter: ['!', ['has', 'heat']],
    layout: { 'line-cap': 'round', 'line-join': 'round' },
    // Nearly solid, so a road shared by many routes shows one clear colour instead of a muddy mix.
    paint: { 'line-color': ['get', 'color'], 'line-opacity': zoomed(11, 0.85, 14, 0.6), 'line-width': zoomed(8, 0.8, 11, 1.7, 14, 2.6, 17, 5) },
  });
  map.addLayer({
    id: 'cp-rail', type: 'line', source: 'cp-lines', filter: ['has', 'heat'],
    layout: { 'line-cap': 'round', 'line-join': 'round' },
    paint: { 'line-color': ['get', 'color'], 'line-width': zoomed(8, 1.8, 12, 4, 15, 6, 18, 14) },
  });
  map.addLayer({
    id: 'cp-line-picked', type: 'line', source: 'cp-lines', filter: ['==', ['get', 'id'], ''],
    layout: { 'line-cap': 'round', 'line-join': 'round' },
    paint: { 'line-color': '#141619', 'line-width': zoomed(9, 3, 14, 5, 17, 9), 'line-opacity': 0.85 },
  });
  map.addLayer({
    id: 'cp-extras', type: 'circle', source: 'cp-extras',
    paint: {
      'circle-radius': [
        'interpolate', ['linear'], ['zoom'],
        9, ['match', ['get', 'kind'], 'weather', 12, 'bunching', 7, 5],
        13, ['match', ['get', 'kind'], 'weather', 34, 'bunching', 14, 8],
      ],
      'circle-color': ['get', 'color'], 'circle-opacity': ['match', ['get', 'kind'], 'incident', 0.95, 0.24],
      'circle-stroke-color': ['match', ['get', 'kind'], 'incident', '#ffffff', ['get', 'color']], 'circle-stroke-width': 1.6,
    },
  });
  map.addLayer({
    id: 'cp-stops', type: 'circle', source: 'cp-stops', minzoom: 13.6,   // bus stops only up close; see styleForMode
    paint: { 'circle-stroke-color': '#ffffff', 'circle-color': ['get', 'color'] },
  });
  map.addLayer({
    id: 'cp-me', type: 'circle', source: 'cp-me',
    paint: { 'circle-radius': 8, 'circle-color': '#FACC15', 'circle-stroke-color': '#141619', 'circle-stroke-width': 3 },
  });
  if (!withLabels) return;
  map.addLayer({
    id: 'cp-stop-label', type: 'symbol', source: 'cp-stops', minzoom: 15.2,
    layout: { 'text-field': ['get', 'name'], 'text-font': FONT, 'text-size': zoomed(11, 11, 15, 13), 'text-anchor': 'left', 'text-offset': [0.9, -0.5], 'text-max-width': 9 },
    paint: { 'text-color': '#2B2E33', 'text-halo-color': '#ffffff', 'text-halo-width': 1.8 },
  });
}

/** Restyles the shared layers for the chosen mode. */
export function styleForMode(map: MapLibreMap, mode: TransportMode) {
  const bus = mode === 'bus';
  map.setLayerZoomRange('cp-stops', bus ? 13.6 : 0, 24);
  map.setPaintProperty('cp-stops', 'circle-radius', bus ? zoomed(13.6, 1.8, 15, 3, 17, 6) : zoomed(8, 1.4, 11, 2.8, 14, 5.5, 17, 9));
  map.setPaintProperty('cp-stops', 'circle-stroke-width', bus ? 1.4 : zoomed(8, 1.4, 12, 2.8, 16, 5));
  // Stations are white with a crowd-coloured ring, so they are not mistaken for trains, which are solid.
  map.setPaintProperty('cp-stops', 'circle-color', bus ? ['get', 'color'] : '#ffffff');
  map.setPaintProperty('cp-stops', 'circle-stroke-color', bus ? '#ffffff' : ['get', 'color']);
  if (map.getLayer('cp-stop-label')) map.setLayerZoomRange('cp-stop-label', bus ? 15.2 : mode === 'metro' ? 11.2 : 10.6, 24);
}

/** Puts the network on the map. For rail, every track piece and station takes the colour of its crowd forecast. */
export function paintNetwork(map: MapLibreMap, network: MapNetwork, live: MapLive | null, ranking: Ranking | null) {
  const rail = network.mode !== 'bus';
  const lines: FeatureCollection = {
    type: 'FeatureCollection',
    features: network.lines.features.map((f) => {
      const crowd = live?.segments[f.properties.id];
      return rail ? { ...f, properties: { ...f.properties, heat: crowd ? crowdColor(painted(crowd, ranking).pct) : '#D6D3C8' } } : f;
    }),
  };
  const stops: FeatureCollection = {
    type: 'FeatureCollection',
    features: network.stops.features.map((f) => {
      const crowd = live?.stations[f.properties.name];
      return { ...f, properties: { ...f.properties, pct: crowd?.pct ?? null, level: crowd?.level ?? null, color: crowd ? crowdColor(painted(crowd, ranking).pct) : '#8C8A7F' } };
    }),
  };
  (map.getSource('cp-lines') as GeoJSONSource).setData(lines);
  (map.getSource('cp-stops') as GeoJSONSource).setData(stops);
}
