import type {
  AccuracyAnswer,
  AlertItem,
  AlertPreferences,
  BusIntelligenceResponse,
  CommuterProfile,
  CorridorComparisonResponse,
  CrowdModelHealthResponse,
  CrowdModelPredictionsResponse,
  DataSourceItem,
  DisruptionMeteringResponse,
  EventReleaseResponse,
  ForecastGridResponse,
  HeatmapResponse,
  HorizonMinutes,
  JourneyServicesResponse,
  ModelMetricEntry,
  ModelStatusResponse,
  PlannerMode,
  RecommendationResponse,
  ReviewAccuracySummary,
  ReviewItem,
  RouteItem,
  RoutePreference,
  SavedJourneyItem,
  ScenarioName,
  ScenarioState,
  SimCompareResponse,
  StopItem,
  TimelineResponse,
  TrainingRunItem,
  TransportMode,
  WeatherLiveResponse,
  WhatsAppTestResponse,
  EmailDelivery,
  EmailTripPayload,
  EtmBusState,
} from '../types/commutepulse';

import { plainWording } from '../config/wording';
import type { MapLive, MapNetwork } from '../map/mapTypes';
import type { XRayResponse } from '../xray/xrayTypes';

const API_BASE = '/api';

/** A refused request, with the HTTP status so callers can react to a specific one. */
export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const accessToken = typeof window !== 'undefined'
    ? window.localStorage.getItem('commutepulse_access_token')
    : null;
  const res = await fetch(`${API_BASE}${path}`, {
    headers: {
      'Content-Type': 'application/json',
      ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
      ...(options?.headers ?? {}),
    },
    ...options,
  });

  if (!res.ok) {
    // The dev proxy answers with an empty 5xx while the backend is starting or stopped.
    let detail =
      res.status >= 500
        ? 'CommutePulse is not responding right now. Please try again in a moment.'
        : `Request failed (${res.status})`;
    try {
      const body = await res.json();
      detail = body.detail || body.message || detail;
    } catch {
      // keep default
    }
    throw new ApiError(detail, res.status);
  }
  return plainWording((await res.json()) as T);
}

export const api = {
  health: () =>
    request<{
      status: string;
      last_updated: string;
      freshness_status: string;
      counts: { routes: number; stops: number; tracked_mtc_buses: number; buses_on_map?: number };
      scenario: ScenarioState;
    }>('/health'),

  getDataSourcesStatus: () =>
    request<{ sources: DataSourceItem[]; last_updated: string }>('/data-sources/status'),

  refreshDataSources: () =>
    request<{ refreshed_at: string }>('/data-sources/refresh', { method: 'POST' }),

  getRoutes: (mode?: TransportMode | 'all', q?: string, limit = 500) => {
    const params = new URLSearchParams({ limit: String(limit) });
    if (mode && mode !== 'all') params.set('mode', mode);
    if (q) params.set('q', q);
    return request<{ routes: RouteItem[] }>(`/routes?${params.toString()}`);
  },

  getStops: (params?: { route_uid?: string; mode?: TransportMode | 'all'; q?: string; limit?: number }) => {
    const sp = new URLSearchParams({ limit: String(params?.limit ?? 250) });
    if (params?.route_uid) sp.set('route_uid', params.route_uid);
    if (params?.mode && params.mode !== 'all') sp.set('mode', params.mode);
    if (params?.q) sp.set('q', params.q);
    return request<{ stops: StopItem[] }>(`/stops?${sp.toString()}`);
  },

  getMapNetwork: (mode: TransportMode, routeUid?: string | null, routeUids?: string[]) =>
    request<MapNetwork>(`/map/network/${mode}${(routeUids?.length || routeUid) ? `?${new URLSearchParams(routeUids?.length ? { route_uids: routeUids.join(',') } : { route_uid: routeUid ?? '' }).toString()}` : ''}`),

  getMapLive: (
    mode: TransportMode,
    horizonMinutes: number,
    routeUid?: string | null,
    serviceCode?: string | null,
    routeUids?: string[],
    serviceCodes?: string[],
  ) => {
    const params = new URLSearchParams({ horizon_minutes: String(horizonMinutes) });
    if (routeUid) params.set('route_uid', routeUid);
    if (serviceCode) params.set('service_code', serviceCode);
    if (routeUids?.length) params.set('route_uids', routeUids.join(','));
    if (serviceCodes?.length) params.set('service_codes', serviceCodes.join(','));
    return request<MapLive>(`/map/live/${mode}?${params.toString()}`);
  },

  compareCorridorModes: (origin: string, destination: string, departureTime = '08:30', horizonMinutes = 15) => {
    const sp = new URLSearchParams({
      origin,
      destination,
      departure_time: departureTime,
      horizon_minutes: String(horizonMinutes),
    });
    return request<CorridorComparisonResponse>(`/corridor/compare?${sp.toString()}`);
  },

  getDepartures: (stop: string, mode?: TransportMode | 'all') => {
    const sp = new URLSearchParams({ stop, limit: '15' });
    if (mode && mode !== 'all') sp.set('mode', mode);
    return request<{
      freshness_status: string;
      last_updated: string | null;
      departures: Array<{
        type: string;
        freshness_status: string;
        transport_mode: string;
        route_uid: string;
        route_short_name?: string;
        stop_name: string;
        predicted_arrival?: string;
        departure_time?: string;
        delay_seconds?: number | null;
      }>;
    }>(`/departures?${sp.toString()}`);
  },

  getHeatmap: (
    horizonMinutes: HorizonMinutes,
    mode?: TransportMode | 'all',
    routeUids?: string[],
  ) => {
    const sp = new URLSearchParams({ horizon_minutes: String(horizonMinutes) });
    if (mode && mode !== 'all') sp.set('mode', mode);
    if (routeUids?.length) sp.set('route_uids', routeUids.join(','));
    return request<HeatmapResponse>(`/crowd/heatmap?${sp.toString()}`);
  },

  getTimeline: (routeUid: string, stopUid: string) =>
    request<TimelineResponse>(
      `/crowd/timeline?route_uid=${encodeURIComponent(routeUid)}&stop_uid=${encodeURIComponent(stopUid)}`,
    ),

  getForecastGrid: (params?: { stop_id?: string; route_uid?: string; mode?: TransportMode | 'all' }) => {
    const sp = new URLSearchParams();
    if (params?.stop_id) sp.set('stop_id', params.stop_id);
    if (params?.route_uid) sp.set('route_uid', params.route_uid);
    if (params?.mode) sp.set('mode', params.mode);
    return request<ForecastGridResponse>(`/forecast?${sp.toString()}`);
  },

  /** Vehicles that match the search, and the chosen one (or the first match) part by part. */
  getXRay: (mode: TransportMode, params: { q?: string; vehicle?: string; route?: string; horizonMinutes: number }) => {
    const sp = new URLSearchParams({ horizon_minutes: String(params.horizonMinutes) });
    if (params.q) sp.set('q', params.q);
    if (params.vehicle) sp.set('vehicle', params.vehicle);
    if (params.route) sp.set('route', params.route);
    return request<XRayResponse>(`/xray/${mode}?${sp.toString()}`);
  },

  getJourneyServices: (params: {
    origin: string;
    destination: string;
    mode: TransportMode;
    route_uid?: string;
    vehicle_id?: string | null;
    travel_date?: string;
    horizon_minutes?: HorizonMinutes;
  }) => {
    const sp = new URLSearchParams({
      origin: params.origin,
      destination: params.destination,
      mode: params.mode,
      horizon_minutes: String(params.horizon_minutes ?? 15),
    });
    if (params.route_uid) sp.set('route_uid', params.route_uid);
    if (params.vehicle_id) sp.set('vehicle_id', params.vehicle_id);
    if (params.travel_date) sp.set('travel_date', params.travel_date);
    return request<JourneyServicesResponse>(`/journey/services?${sp.toString()}`);
  },

  getRecommendations: (payload: {
    origin: string;
    destination: string;
    transport_mode: PlannerMode;
    preference: RoutePreference;
    departure_time: string;
    travel_date?: string;
    arrival_by?: boolean;
    horizon_minutes?: HorizonMinutes;
    weights?: {
      w1_time: number;
      w2_crowd: number;
      w3_reliability: number;
      w4_transfer: number;
    };
    load_guard_threshold_pct?: number;
    redirected_passengers?: number;
    user_id?: string;
    follow_model?: 'fixed' | 'mnl';
    need_space?: boolean;
  }, signal?: AbortSignal) =>
    request<RecommendationResponse>('/recommendations', {
      method: 'POST',
      body: JSON.stringify(payload),
      signal,
    }),

  getReviews: (routeUid?: string) =>
    request<{ reviews: ReviewItem[]; accuracy_summary?: ReviewAccuracySummary; freshness_status: string }>(
      routeUid ? `/reviews?route_uid=${encodeURIComponent(routeUid)}` : '/reviews',
    ),

  submitReview: (payload: {
    transport_mode: TransportMode;
    route_uid: string;
    stop_uid: string;
    observation_time: string;
    crowd_rating: string;
    accuracy_feedback?: AccuracyAnswer;
    predicted_level?: string;
    coach_note?: string;
    comment?: string;
  }) =>
    request<ReviewItem>('/reviews', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  getAlerts: () =>
    request<{ alerts: AlertItem[]; preferences: AlertPreferences; freshness_status: string }>('/alerts'),

  updateAlertPreferences: (payload: Partial<AlertPreferences>) =>
    request<AlertPreferences>('/alerts/preferences', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  subscribeWhatsApp: (phoneNumber: string, consent = true) =>
    request<{ subscribed: boolean } & AlertPreferences>('/alerts/subscribe', {
      method: 'POST',
      body: JSON.stringify({ phone_number: phoneNumber, consent }),
    }),

  startWhatsAppVerification: (phoneNumber: string, consent: boolean) =>
    request<{
      verification_started: boolean;
      provider_status: string;
      detail: string;
      phone_masked: string;
      provider_message_id: string | null;
    }>('/alerts/whatsapp/start-verification', {
      method: 'POST',
      body: JSON.stringify({ phone_number: phoneNumber, consent }),
    }),

  verifyWhatsAppNumber: (phoneNumber: string, otp: string) =>
    request<{ verified: boolean; phone_masked: string }>('/alerts/whatsapp/verify', {
      method: 'POST',
      body: JSON.stringify({ phone_number: phoneNumber, otp }),
    }),

  updateWhatsAppPreference: (enabled: boolean) =>
    request<AlertPreferences>('/alerts/whatsapp/preference', {
      method: 'POST',
      body: JSON.stringify({ enabled }),
    }),

  getSimCompare: () => request<SimCompareResponse>('/sim/compare'),

  getCrowdModelHealth: () => request<CrowdModelHealthResponse>('/crowd-model/health'),

  getCrowdModelPredictions: (params?: {
    mode?: 'all' | 'bus' | 'metro' | 'suburban';
    line?: string;
    stop?: string;
    horizon_hours?: number;
    refresh?: boolean;
    limit?: number;
  }) => {
    const sp = new URLSearchParams();
    if (params?.mode) sp.set('mode', params.mode);
    if (params?.line) sp.set('line', params.line);
    if (params?.stop) sp.set('stop', params.stop);
    if (params?.horizon_hours !== undefined) sp.set('horizon_hours', String(params.horizon_hours));
    if (params?.refresh) sp.set('refresh', 'true');
    if (params?.limit) sp.set('limit', String(params.limit));
    return request<CrowdModelPredictionsResponse>(`/crowd-model/predictions?${sp.toString()}`);
  },

  getWeather: (preferLive = false) =>
    request<WeatherLiveResponse>(`/weather?prefer_live=${preferLive}`),

  getBusIntelligence: (preferLive = false) =>
    request<BusIntelligenceResponse>(`/buses/intelligence?prefer_live=${preferLive}`),

  testWhatsAppAlert: (payload: {
    phone_number: string;
    trip_label: string;
    level: string;
    alternative: string;
    occupancy_delta: number;
    inside_lock_window: boolean;
    severe_event: boolean;
    use_template?: boolean;
    template_name?: string;
    provider?: 'auto' | 'meta' | 'twilio';
    meta_access_token?: string;
    meta_phone_number_id?: string;
    twilio_account_sid?: string;
    twilio_auth_token?: string;
    twilio_whatsapp_from?: string;
  }) =>
    request<WhatsAppTestResponse>('/alerts/whatsapp-test', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  saveWhatsAppConfig: (payload: {
    provider: 'meta' | 'twilio' | 'none';
    meta_access_token?: string;
    meta_phone_number_id?: string;
    twilio_account_sid?: string;
    twilio_auth_token?: string;
    twilio_whatsapp_from?: string;
    whatsapp_verify_token?: string;
  }) =>
    request<{ saved: boolean } & AlertPreferences>('/alerts/whatsapp-config', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  getDisruptionMetering: (waiting = 300, arrivalRate = 40, disruptionMin = 20) =>
    request<DisruptionMeteringResponse>(
      `/disruption/metering?waiting=${waiting}&arrival_rate=${arrivalRate}&disruption_min=${disruptionMin}`,
    ),

  getEventRelease: (attendees = 20000, transitShare = 0.4, tauMin = 30) =>
    request<EventReleaseResponse>(
      `/events/release?attendees=${attendees}&transit_share=${transitShare}&tau_min=${tauMin}`,
    ),

  getEtmBuses: () =>
    request<{
      buses: EtmBusState[];
    }>('/etm/buses'),

  getEtmState: (busId: string) =>
    request<EtmBusState>(`/etm/state?bus_id=${encodeURIComponent(busId)}`),

  issueEtmTicket: (payload: {
    bus_id: string;
    trip_uid: string;
    route_uid: string;
    from_stop_uid: string;
    to_stop_uid: string;
    passenger_count: number;
    payment_mode: 'CASH' | 'UPI';
    event_id?: string;
  }) =>
    request<{ status: string; ticket: { event_id: string }; state: EtmBusState; physics?: unknown }>('/etm/ticket', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  startEtmTrip: (payload: { bus_id: string; route_uid: string; trip_uid?: string }) =>
    request<{ status: string; state: EtmBusState }>('/etm/trips/start', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  moveEtmNextStop: (busId: string, tripUid: string) =>
    request<{ status: string; alighted_count?: number; state: EtmBusState }>('/etm/next-stop', {
      method: 'POST',
      body: JSON.stringify({ bus_id: busId, trip_uid: tripUid }),
    }),

  setScenario: (scenario: ScenarioName, loadGuardPct?: number) =>
    request<ScenarioState>('/simulator/scenario', {
      method: 'POST',
      body: JSON.stringify({
        scenario,
        ...(loadGuardPct !== undefined ? { load_guard_max_occupancy_pct: loadGuardPct } : {}),
      }),
    }),

  getModelStatus: () => request<ModelStatusResponse>('/model/status'),

  getModelMetrics: () =>
    request<{
      metrics: ModelMetricEntry[];
      last_updated: string | null;
      source: string;
      report: Record<string, unknown>;
    }>('/model/metrics'),

  getTrainingRuns: () => request<TrainingRunItem[]>('/model/training-runs'),

  /** Opens an existing account. Status 409 means it has no password yet; set_password saves the one given. */
  logIn: (payload: { phone_number?: string; email?: string; password: string; set_password: boolean }) =>
    request<{ profile: CommuterProfile; access_token: string }>('/auth/login', { method: 'POST', body: JSON.stringify(payload) }),

  /** Creates an account; refused when these contact details already have one. */
  signUp: (payload: {
    full_name: string;
    phone_number?: string;
    email?: string;
    password: string;
    privacy_consent: boolean;
  }) =>
    request<{
      signed_in: boolean;
      auth_mode: string;
      access_token: string;
      profile: CommuterProfile;
    }>('/auth/signin', { method: 'POST', body: JSON.stringify(payload) }),

  getProfile: (userUid: string) => request<CommuterProfile>(`/profile/${encodeURIComponent(userUid)}`),

  updateProfile: (
    userUid: string,
    payload: Partial<{
      full_name: string;
      preferred_language: 'en' | 'ta' | 'te' | 'hi';
      home_area: string;
      work_area: string;
      preferred_modes: TransportMode[];
      morning_time: string;
      evening_time: string;
      whatsapp_opt_in: boolean;
      accessibility_pref: 'standard' | 'minimal_walking' | 'seat_priority';
    }>,
  ) =>
    request<CommuterProfile>(`/profile/${encodeURIComponent(userUid)}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),

  deleteProfile: (userUid: string) =>
    request<{ deleted: boolean }>(`/profile/${encodeURIComponent(userUid)}`, { method: 'DELETE' }),

  getSavedJourneys: (userUid: string) =>
    request<{ journeys: SavedJourneyItem[] }>(`/journeys/${encodeURIComponent(userUid)}`),

  saveJourney: (
    userUid: string,
    payload: {
      origin: string;
      destination: string;
      transport_mode: string;
      departure_time: string;
      route_uid?: string;
      route_code?: string;
      label?: string;
      is_favourite?: boolean;
    },
  ) =>
    request<SavedJourneyItem>(`/journeys/${encodeURIComponent(userUid)}`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  deleteSavedJourney: (userUid: string, id: number) =>
    request<{ deleted: boolean }>(`/journeys/${encodeURIComponent(userUid)}/${id}`, { method: 'DELETE' }),

  sendTripEmail: (payload: EmailTripPayload) =>
    request<EmailDelivery>('/alerts/email/send', { method: 'POST', body: JSON.stringify(payload) }),

  triggerTraining: (adminKey: string) =>
    request<{ status: string }>('/model/train', {
      method: 'POST',
      headers: { 'X-Admin-Key': adminKey },
    }),
};
