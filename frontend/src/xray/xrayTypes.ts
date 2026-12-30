import type { CrowdValue } from '../map/mapTypes';
import type { TransportMode } from '../types/commutepulse';

/** One bus or train in the list to choose from. */
export interface XRayVehicle extends CrowdValue {
  id: string;
  route_uid: string | null;
  code: string;
  title: string;
  detail: string;
  place: string | null;
}

/** A coach of a train, or one side of the front, middle or rear of a bus. */
export interface XRayPart extends CrowdValue {
  id: string;
  label: string;
  coach_type?: string;
  measurement_status?: string;
  row: 'Front' | 'Middle' | 'Rear' | null;
  side: 'left' | 'right' | null;
}

export interface XRayDetail extends XRayVehicle {
  parts: XRayPart[];
  best: string;
  where: string;
  /** The freest coach that is never reserved for women, when `best` might be. */
  open_to_all: string | null;
}

export interface XRayResponse {
  mode: TransportMode;
  shown_time: string;
  total: number;
  vehicles: XRayVehicle[];
  selected: XRayDetail | null;
}
