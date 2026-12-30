export type TransportMode = 'bus' | 'suburban_train' | 'metro';
export type PlannerMode = TransportMode | 'all' | 'bus_metro' | 'bus_suburban';
export type CrowdLevel = 'low' | 'moderate' | 'high' | 'very_high';
export type AccuracyAnswer = 'higher' | 'as_predicted' | 'lower';
export type HorizonMinutes = number;
export type ScreenTab = 'home' | 'map' | 'coach' | 'journeys' | 'alerts' | 'profile' | 'model_lab' | 'etm';
export type RoutePreference = 'least_crowded' | 'balanced' | 'fastest';
export type ScenarioName = 'normal' | 'heavy_rain' | 'chepauk_cricket' | 'service_delay';

export interface ScenarioState {
  scenario: ScenarioName;
  is_simulated: boolean;
  load_guard_max_occupancy_pct: number;
  label: string;
}

export interface EtmStop {
  sequence: number;
  stop_uid: string;
  name: string;
}

export interface EtmBusState {
  bus_id: string;
  trip_uid: string;
  route_uid: string;
  route_short_name: string;
  route_long_name: string;
  capacity: number;
  current_stop: EtmStop;
  upcoming_stops: EtmStop[];
  stops: EtmStop[];
  onboard_passengers: number;
  occupancy_pct: number;
  crowd_level: string;
  waiting_passengers: number;
  left_behind_passengers: number;
  available_capacity: number;
  measurement_type: string;
  is_simulated: boolean;
  updated_at: string;
}

export interface RouteItem {
  route_uid: string;
  gtfs_route_id: string;
  short_name: string;
  long_name: string;
  transport_mode: TransportMode;
  assumed_capacity: number | null;
  capacity_basis: string;
  color_hex: string;
  source: string;
}

export interface StopItem {
  stop_uid: string;
  gtfs_stop_id: string;
  name: string;
  transport_mode: TransportMode;
  latitude: number;
  longitude: number;
  source: string;
}

export interface LiveBusPosition {
  vehicle_uid: string;
  route_uid: string | null;
  route_short_name?: string | null;
  route_long_name?: string | null;
  trip_uid: string | null;
  transport_mode: TransportMode;
  latitude: number;
  longitude: number;
  bearing: number | null;
  speed_mps: number | null;
  next_stop_name?: string | null;
  upcoming_stops?: string[];
  estimated_crowd_pct?: number | null;
  source_timestamp: string;
  freshness_status: string;
}

export interface NetworkModeResponse {
  transport_mode: TransportMode;
  total_routes_in_gtfs: number;
  total_stops_in_gtfs: number;
  gps_tracking_available: boolean;
  coverage_note: string;
  shapes: Array<{
    route_uid: string;
    route_short_name: string;
    route_long_name: string;
    transport_mode: TransportMode;
    color_hex: string;
    coordinates: Array<[number, number]>;
  }>;
  stops: Array<{
    stop_uid: string;
    gtfs_stop_id: string;
    name: string;
    transport_mode: TransportMode;
    latitude: number;
    longitude: number;
    is_interchange: boolean;
    source: string;
  }>;
}

export interface CorridorComparisonResponse {
  timestamp: string;
  origin: string;
  destination: string;
  departure_time: string;
  comparisons: Array<{
    mode_key: string;
    mode_label: string;
    available: boolean;
    message: string;
    option: RecommendationCandidate | null;
  }>;
}

export interface CommuterProfile {
  user_uid: string;
  full_name: string;
  role: 'passenger' | 'conductor';
  conductor_bus_ids: string[];
  phone_masked: string | null;
  email_masked: string | null;
  auth_mode: string;
  preferred_language: 'en' | 'ta' | 'te' | 'hi';
  home_area: string | null;
  work_area: string | null;
  preferred_modes: TransportMode[];
  morning_time: string;
  evening_time: string;
  whatsapp_opt_in: boolean;
  whatsapp_phone_masked?: string | null;
  whatsapp_verified?: boolean;
  accessibility_pref: 'standard' | 'minimal_walking' | 'seat_priority';
  privacy_consent: boolean;
  updated_at: string;
}

export interface SavedJourneyItem {
  id: number;
  origin: string;
  destination: string;
  transport_mode: string;
  departure_time: string;
  route_uid: string | null;
  route_code: string | null;
  label: string | null;
  is_favourite: boolean;
  created_at: string;
}

export interface DataSourceItem {
  source_name: string;
  transport_mode: string;
  data_type: string;
  endpoint_or_download_url: string;
  fields_available: string;
  date_range: string;
  refresh_interval: string;
  authentication_required: string;
  license_or_attribution: string;
  status: string;
  last_successful_fetch: string | null;
  record_count: number;
  data_quality: string;
  limitations: string;
  last_error: string | null;
}

export interface HeatmapStopPoint {
  stop_uid: string;
  stop_name: string;
  route_uid: string;
  route_short_name: string;
  route_long_name: string;
  transport_mode: TransportMode;
  latitude: number;
  longitude: number;
  crowd_pressure_index: number;
  estimated_occupancy_pct: number;
  waiting_passengers_p: number;
  crowd_level: CrowdLevel;
  predicted_delay_seconds: number;
  measurement_type: string;
  freshness_status: string;
  confidence: number;
  last_updated: string;
}

export interface RouteShapeLine {
  route_uid: string;
  route_short_name: string;
  transport_mode: TransportMode;
  color_hex: string;
  bunching_pct?: number | null;
  coordinates: Array<[number, number]>;
}

export interface BunchingHotspot {
  stop_name: string;
  bunched_events: number;
  latitude: number;
  longitude: number;
  routes: string[];
}

export interface LiveIncidentItem {
  id: string;
  type: string;
  severity: number;
  title: string;
  description: string;
  latitude: number | null;
  longitude: number | null;
  source: string;
}

export interface HeatmapResponse {
  horizon_minutes: HorizonMinutes;
  generated_at: string;
  source: string;
  freshness_status: string;
  data_type: string;
  scenario: ScenarioState;
  stops: HeatmapStopPoint[];
  route_shapes: RouteShapeLine[];
  bunching_hotspots?: BunchingHotspot[];
  recent_bunched_pairs?: Array<{
    time: string;
    route: string;
    stop_name: string;
    lead_bus: string;
    follower_bus: string;
    distance_m: number;
    recommendation: string;
  }>;
  active_incidents?: LiveIncidentItem[];
  dwell_summary?: {
    active_dwell_stops: number;
    median_dwell_sec: number;
    top_busy_stops: Array<{ stop_code: string; dwell_sec: number; est_boardings_signal: number }>;
  };
  live_weather?: WeatherLiveResponse['current'];
  crowd_model_summary?: Record<string, CrowdModelModeSummary>;
  crowd_model_stops?: CrowdModelPrediction[];
  crowd_model_meta?: {
    model_version: string;
    provenance: string;
    prediction_timestamp: string;
    any_stale: boolean;
  };
}

export interface CrowdModelPrediction {
  mode: 'bus' | 'metro' | 'suburban';
  line: string;
  direction: string;
  stop_id: string;
  stop_name: string;
  stop_seq: number;
  latitude: number | null;
  longitude: number | null;
  predicted_load_pct: number;
  crowd_level: 'Low' | 'Medium' | 'High';
  services_in_hour: number;
  capacity_per_hour: number;
  live_active_buses: number | null;
  prediction_timestamp: string;
  source_data_timestamp: string | null;
  data_freshness: string;
  is_stale: boolean;
  model_version: string;
  provenance: string;
  uncertainty_note: string;
  input_sources: {
    weather: string;
    service: string;
    event_nearby: boolean;
  };
}

export interface CrowdModelModeSummary {
  mode: 'bus' | 'metro' | 'suburban';
  lines: string[];
  prediction_count: number;
  avg_predicted_load_pct: number;
  peak_predicted_load_pct: number;
  peak_stop_name: string;
  peak_line: string;
  peak_crowd_level: 'Low' | 'Medium' | 'High';
  data_freshness: string;
  provenance: string;
}

export interface CrowdModelPredictionsResponse {
  prediction_timestamp: string;
  target_timestamp: string;
  horizon_hours: number;
  scenario: string;
  model_version: string;
  provenance: string;
  source_data_timestamps: Record<string, string | null>;
  any_stale: boolean;
  cache_hit: boolean;
  cache_age_seconds: number;
  filtered_count: number;
  summary_by_mode: Record<string, CrowdModelModeSummary>;
  unavailable_features: string[];
  predictions: CrowdModelPrediction[];
}

export interface CrowdModelHealthResponse {
  status: string;
  model_file: string;
  model_version: string;
  num_trees: number;
  objective: string;
  target: string;
  crowd_level_thresholds: Record<string, string>;
  provenance: string;
  honesty_disclaimer: string;
  feature_count: number;
  auto_refresh_interval_seconds: number;
  stale_after_seconds: number;
  feature_mapping: Array<{ feature: string; type: string; source: string; status: string }>;
  unavailable_features: string[];
}

export interface WeatherLiveResponse {
  timestamp: string;
  open_meteo_status: string;
  reclaim_stations_status: string;
  weather_freshness?: string;
  source_name?: string;
  openweather_configured: boolean;
  api_key_required_for_base_weather: boolean;
  api_note: string;
  current: {
    temperature_c: number;
    feels_like_c?: number | null;
    humidity_pct: number;
    wind_speed_kmh?: number | null;
    rain_mm: number;
    station_precip_mm: number;
    rain_probability_pct?: number | null;
    weather_code?: number | null;
    condition: string;
    chennai_avg_aqi: number | null;
    observed_at: string | null;
  };
  weather_impact?: {
    has_rain_warning: boolean;
    level: 'low' | 'moderate' | 'high';
    headline: string;
    advice: string;
  };
  hourly_forecast: Array<{
    time: string;
    iso_time?: string;
    temp_c: number | null;
    rain_mm: number;
    rain_prob_pct?: number | null;
    wind_kmh?: number | null;
    weather_code?: number | null;
    condition?: string;
  }>;
  daily_forecast?: Array<{
    date: string;
    temp_max_c: number | null;
    temp_min_c: number | null;
    rain_sum_mm: number;
    rain_prob_max_pct: number | null;
    condition: string;
  }>;
  chennai_stations: Array<{
    name: string;
    source: string;
    condition_text: string | null;
    temp_c: number | null;
    humidity: number | null;
    precip_mm: number;
    wind_kph: number | null;
    aqi_in: number | null;
    latitude?: number | null;
    longitude?: number | null;
    updated_at: string | null;
  }>;
}

export interface BusIntelligenceResponse {
  timestamp: string;
  source: string;
  statuses: Record<string, string>;
  coverage: { fixes?: number; buses?: number; routes?: number; speed_samples?: number };
  dwell_summary: {
    active_dwell_stops: number;
    median_dwell_sec: number;
    top_busy_stops: Array<{ stop_code: string; dwell_sec: number; est_boardings_signal: number }>;
  };
  eta_uncertainty_vehicles: number;
  bunching: {
    total_pairs: number;
    total_bunched: number;
    rule: { bunch_m: number; min_headway: number };
    hotspots: BunchingHotspot[];
    recent_pairs: Array<{
      time: string;
      route: string;
      stop_name: string;
      lead_bus: string;
      follower_bus: string;
      distance_m: number;
      recommendation: string;
    }>;
    top_bunched_routes: Array<{ route: string; name: string; bunched: number; bunch_pct: number }>;
  };
  fleet_breakdown: Array<{ code: string; label: string; active_buses_peak: number }>;
  route_reliability_sample: Array<{
    route: string;
    trips_14d: number;
    buses_14d: number;
    bunched_pairs: number;
    bunching_pct: number;
    reliability_score: number;
  }>;
  incidents: LiveIncidentItem[];
  speeds_median_kmph: number;
}

export interface WhatsAppTestResponse {
  timestamp: string;
  delivered: boolean;
  configured: boolean;
  status: string;
  detail: string;
  wa_me_url?: string;
  provider_message_id?: string | null;
  template: { template_name: string; language: string; rendered_preview: string };
  preferences: AlertPreferences;
}

export interface DisruptionMeteringResponse {
  timestamp: string;
  source: string;
  metering: {
    stranded_total: number;
    total_spare_per_min: number;
    estimated_clear_minutes: number;
    can_beat_arrival_rate: boolean;
    status_note: string;
    backups: Array<{ name: string; spare_per_min: number; share_pct: number; meter_told_per_min: number }>;
  };
  nearby_reach: Array<{ option_id: string; room: number; distance_m: number; reachable: boolean; weight: number; nearby_share: number }>;
}

export interface EventReleaseResponse {
  source: string;
  attendees: number;
  transit_share: number;
  tau_min: number;
  total_transit_riders: number;
  peak_arrivals_per_min: number;
  series: Array<{ minute: number; arrivals_per_min: number; cumulative_arrivals: number }>;
}

export interface TimelinePoint {
  horizon_minutes: HorizonMinutes;
  label: string;
  crowd_pressure_index: number;
  estimated_occupancy_pct: number;
  waiting_passengers_p: number;
  onboard_passengers_v: number;
  crowd_level: CrowdLevel;
  predicted_delay_seconds: number;
}

export interface TimelineResponse {
  route_uid: string;
  route_short_name: string;
  stop_uid: string;
  stop_name: string;
  freshness_status: string;
  last_updated: string | null;
  source: string;
  points: TimelinePoint[];
}

export interface ForecastPoint {
  horizon_minutes: number;
  ts: string;
  label: string;
  trip_id: string;
  occ_p10: number;
  occ_p50: number;
  occ_p90: number;
  level: 'green' | 'orange' | 'red';
  board_prob: number;
  confidence: 'low' | 'medium' | 'high';
  crowd_pressure_index: number;
  estimated_occupancy_pct: number;
  waiting_passengers_p: number;
  crowd_level: CrowdLevel;
}

export interface ForecastGridResponse {
  stop_id: string;
  stop_name: string;
  route_uid: string;
  route_short_name: string;
  step_min: number;
  source: string;
  measurement_status: string;
  confidence: string;
  last_updated: string | null;
  freshness_status: string;
  points: ForecastPoint[];
}

export interface RecommendationCandidate {
  option_type: 'primary' | 'alternative';
  route_uid: string;
  route_code: string;
  route_name: string;
  transport_mode: TransportMode;
  combo_mode?: string | null;
  legs?: TripLeg[];
  origin_stop_name: string;
  destination_stop_name?: string;
  transfer_point?: string | null;
  walking_distance_m?: number | null;
  suggested_departure: string;
  estimated_arrival?: string;
  estimated_travel_min: number;
  expected_wait_min: number;
  transfer_count: number;
  disruption_count?: number;
  disruption_status?: string;
  disruption_notices?: Array<{
    category: string;
    title: string;
    severity: string;
    source: string;
  }>;
  fare_note?: string;
  crowd_pressure_index: number;
  estimated_occupancy_pct: number;
  projected_occupancy_after_redirect_pct: number;
  crowd_level: CrowdLevel;
  objective_score_j: number;
  load_guard_passed: boolean;
  load_guard_note: string;
  measurement_type: string;
  freshness_status: string;
  confidence: number;
  last_updated: string;
  explanation: string;
  backup_tip?: string;
}

/** One ride of a trip: the exact bus number, metro line or train. */
export interface TripLeg {
  transport_mode: TransportMode;
  route_uid: string;
  route_code: string;
  headsign: string;
  board_at: string;
  get_down_at: string;
  depart: string;
  arrive: string;
  estimated_occupancy_pct: number;
  crowd_level: CrowdLevel;
  time_estimated: boolean;
}

export interface CalmerOption {
  occupancy_change_pct: number;
  option: RecommendationCandidate;
}

export interface BetterTime extends CalmerOption {
  departure_time: string;
  shift_minutes: number;
}

/** Advice returned only when the usual service is forecast above 50% full. */
export interface CrowdRelief {
  requested_time: string;
  crowded_service: RecommendationCandidate;
  calmer_options: CalmerOption[];
  better_times: BetterTime[];
  avoid: Pick<RecommendationCandidate, 'transport_mode' | 'route_code' | 'suggested_departure' | 'estimated_occupancy_pct'>[];
  message: string;
}

export interface RecommendationResponse {
  origin: string;
  destination: string;
  departure_time: string;
  preference: RoutePreference;
  scenario: ScenarioName;
  route_available?: boolean;
  weights_used: {
    w1_time: number;
    w2_crowd: number;
    w3_reliability: number;
    w4_transfer: number;
  };
  load_guard_threshold_pct: number;
  redirected_batch_evaluated: number;
  anti_herding_note: string;
  stability_applied: boolean;
  stability_note: string;
  has_viable_alternative: boolean;
  honest_status_message: string;
  stale_data_warnings: string[];
  freshness_status: string;
  last_updated: string;
  source: string;
  primary_decision: RecommendationCandidate | null;
  alternatives: RecommendationCandidate[];
  crowd_relief?: CrowdRelief | null;
  /** Set when the requested time has already passed today. */
  time_note?: string | null;
  balancing?: {
    all_options_busy: boolean;
    advice_label: string;
    assigned_option_id: string | null;
    locked_window: boolean;
    stress_test_100pct_passed: boolean;
    follow_model: string;
    kalman_review_count: number;
    naive_vs_balanced: {
      naive_target_option: string;
      naive_projected_peak_occ_pct: number;
      balanced_projected_peak_occ_pct: number;
      theta_redirect_pct: number;
    };
    options: Array<{
      option_id: string;
      label: string;
      balanced_share: number;
      allocated_users: number;
      choice_probability: number;
      post_board_occ_pct: number;
      platform_density_ped_m2: number;
      platform_los_flag: string;
    }>;
  };
}

export interface JourneyServiceMatch {
  route_uid: string;
  route_short_name: string;
  route_long_name: string;
  transport_mode: TransportMode;
  origin_stop_uid: string;
  origin_stop_name: string;
  destination_stop_uid: string;
  destination_stop_name: string;
  direction: string;
  stop_hops: number;
  estimated_duration_min: number;
  next_departure: string | null;
  estimated_arrival: string | null;
}

export interface JourneyServicesResponse {
  timestamp: string;
  origin: string;
  destination: string;
  transport_mode: TransportMode;
  available: boolean;
  message: string;
  services: JourneyServiceMatch[];
  selected_service: JourneyServiceMatch | null;
  upcoming_departures: Array<{
    route_uid: string;
    route_short_name: string;
    headsign: string;
    departure_time: string;
    arrival_time: string;
    transport_mode: TransportMode;
    freshness_status: string;
    source: string;
  }>;
  crowd_prediction: {
    predicted_load_pct: number;
    crowd_level: 'Low' | 'Medium' | 'High';
    associated_stop: string;
    associated_service: string;
    prediction_timestamp: string;
    horizon_minutes: number;
    data_freshness: string;
    confidence: string;
    provenance: string;
  } | null;
}

export interface SelectedJourneyContext {
  origin: string;
  destination: string;
  travelMode: PlannerMode;
  departureTime: string;
  travelDate?: string;
  arrivalBy?: boolean;
  horizonMinutes?: HorizonMinutes;
  selectedVehicleId?: string | null;
  selectedOption: RecommendationCandidate | null;
  availableOptions: RecommendationCandidate[];
}

export interface ReviewItem {
  id: number;
  transport_mode: TransportMode;
  route_uid: string;
  route_short_name: string;
  stop_uid: string;
  stop_name: string;
  observation_time: string;
  crowd_rating: CrowdLevel;
  accuracy_feedback: AccuracyAnswer | null;
  predicted_level: string | null;
  coach_note: string | null;
  comment: string | null;
  signal_type: string;
  created_at: string;
}

export interface ReviewAccuracySummary {
  total_rated: number;
  as_predicted_count: number;
  higher_count: number;
  lower_count: number;
  accuracy_pct: number | null;
}

export interface AlertItem {
  id: number;
  category: 'crowd_surge' | 'departure_reminder' | 'route_disruption' | 'alternative_departure' | 'email_alert';
  severity: 'info' | 'warning' | 'critical';
  title: string;
  message: string;
  route_uid: string | null;
  source: string;
  created_at: string;
  is_read: boolean;
}

export interface AlertPreferences {
  whatsapp_pre_trip_enabled: boolean;
  crowd_surge_enabled: boolean;
  rain_event_enabled: boolean;
  auto_multimodal_enabled: boolean;
  departure_reminders_enabled: boolean;
  route_disruption_enabled: boolean;
  morning_departure: string;
  evening_departure: string;
  whatsapp_opt_in: boolean;
  whatsapp_phone_masked?: string | null;
  whatsapp_verified?: boolean;
  whatsapp_consent_ts: string | null;
  alerts_sent_today: number;
  daily_limit: number;
  sample_template?: {
    template_name: string;
    language: string;
    rendered_preview: string;
  };
  whatsapp_status: string;
  whatsapp_configured: boolean;
  whatsapp_note: string;
}

export interface EmailTripPayload {
  email: string;
  origin: string;
  destination: string;
  transport_mode: PlannerMode;
  departure_time: string;
  travel_date?: string;
  arrival_by?: boolean;
}

export interface EmailDelivery {
  status: 'sent' | 'preview' | 'failed';
  delivered: boolean;
  detail: string;
  subject: string;
  message: string;
}

export interface SimCompareResponse {
  timestamp: string;
  source: string;
  disclaimer: string;
  worked_scenario: {
    source: string;
    note: string;
    cases: Array<{
      label: string;
      train_a: number;
      train_b: number;
      train_c: number;
      bus_d_added: number;
      train_a_pct: number;
      train_b_pct: number;
      train_c_pct: number;
      bus_d_pct: number;
    }>;
  };
  monte_carlo_100: {
    source: string;
    seeds: number;
    theta_redirect_pct: number;
    results: Array<{
      follow_rate_pct: number;
      naive_avg_peak_occ_pct: number;
      balanced_avg_peak_occ_pct: number;
      naive_vehicles_over_70pct: number;
      balanced_vehicles_over_70pct: number;
      simulated_overcrowded_boarding_reduction_pct: number;
    }>;
  };
  adoption_and_damping?: {
    source: string;
    adoption_curve: Array<{
      adoption_pct: number;
      advised_riders: number;
      peak_train_occ_pct: number;
      train_a_occ_pct: number;
      train_b_occ_pct: number;
    }>;
    damping_comparison: Array<{
      step: string;
      target_share_pct: number;
      undamped_share_pct: number;
      damped_share_pct: number;
      undamped_swing_pct: number;
      damped_swing_pct: number;
    }>;
  };
  quantile_model_report: {
    source: string;
    trained_at: string;
    train_period: string;
    test_period: string;
    metrics: {
      train_rows: number;
      test_rows: number;
      mae_p50_pax_per_min: number;
      level_accuracy_pct: number;
      interval_coverage_10_90_pct: number;
    };
  } | null;
}

export interface ModelStatusResponse {
  timestamp: string;
  record_counts: Record<string, number>;
  models_by_task: Record<
    string,
    {
      model_task: string;
      version: string;
      algorithm: string;
      dataset_name: string;
      training_records: number;
      val_mae: number | null;
      test_mae: number | null;
      test_rmse: number | null;
      test_r2: number | null;
      status: string;
      deployment_status: string;
      trained_at: string;
      notes: string | null;
    }
  >;
}

export interface ModelMetricEntry {
  model_task: string;
  model_version: string;
  algorithm: string;
  split_name: string;
  mae: number;
  rmse: number;
  r2: number;
  mape_safe: number | null;
  sample_count: number;
  is_real_data: boolean;
}

export interface TrainingRunItem {
  id: number;
  model_task: string;
  started_at: string;
  finished_at: string | null;
  status: string;
  trigger_reason: string;
  candidate_version: string | null;
  promoted: boolean;
  message: string;
}
