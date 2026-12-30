import type { FeatureCollection, LineString, Point } from 'geojson';
import type { CrowdLevel, TransportMode } from '../types/commutepulse';

export interface LineProps {
  id: string;
  code: string;
  name: string;
  color: string;
  lane: number;
}

export interface MapNetwork {
  mode: TransportMode;
  lines: FeatureCollection<LineString, LineProps>;
  stops: FeatureCollection<Point, { uid: string; name: string }>;
}

export interface CrowdValue {
  pct: number;
  level: CrowdLevel;
}

/** A bus and the road around its last GPS report. */
export interface MapBus extends CrowdValue {
  id: string;
  route_uid: string | null;
  code: string | null;
  name: string | null;
  bearing: number | null;
  /** [lon, lat] along the road, in driving direction. */
  path: [number, number][];
  /** Metres along the path of the last report. */
  start: number;
  /** Metres per second to move it on with until the next report. */
  speed: number;
  /** False when it is away from its mapped route, so nobody knows the road ahead. */
  on_road: boolean;
  parked: boolean;
  seen_at: string;
}

/** A train on its timetable. */
export interface MapTrain {
  id: string;
  route_uid: string;
  code: string;
  name: string;
  color: string;
  from: string;
  towards: string;
  /** [lon, lat, epoch seconds] for the whole trip. */
  track: [number, number, number][];
  legs: (CrowdValue & { until: number; next: string })[];
}

export interface MapLive {
  mode: TransportMode;
  server_time: number;
  shown_time: number;
  horizon_minutes: number;
  tracking: 'gps' | 'last_known' | 'timetable';
  last_update: string | null;
  note: string;
  vehicles: MapBus[];
  trains: MapTrain[];
  segments: Record<string, CrowdValue>;
  stations: Record<string, CrowdValue>;
}

/** What the page shows about a tapped vehicle. */
export interface PickedVehicle extends CrowdValue {
  id: string;
  mode: TransportMode;
  routeUid: string | null;
  code: string;
  title: string;
  detail: string;
  next: string | null;
  seenAt: string | null;
  /** Rank among the other vehicles, set while colours compare them. */
  rank: CrowdValue | null;
}
