import { render, screen, fireEvent, within } from '@testing-library/react';
import { describe, expect, it, vi, beforeEach } from 'vitest';
import { vehicleOf } from './xray/testVehicle';
import { App } from './App';

/** Pages are reached through the menu button; the links are not on screen before it is pressed. */
function openPage(name: string) {
  expect(screen.queryByRole('navigation')).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Open menu' }));
  fireEvent.click(within(screen.getByRole('navigation')).getByRole('button', { name }));
}

describe('CommutePulse Real-Data Frontend', () => {
  beforeEach(() => {
    window.localStorage.clear();
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input);
        let data: unknown = {};
        if (url.includes('/auth/signin') || url.includes('/profile/')) {
          const prof = {
            user_uid: 'usr_test_1',
            full_name: 'Karthik Rajan',
            role: 'passenger',
            conductor_bus_ids: [],
            phone_masked: '+91 ••••••3210',
            email_masked: null,
            auth_mode: 'development_mode',
            preferred_language: 'en',
            home_area: 'Tambaram',
            work_area: 'Guindy',
            preferred_modes: ['bus', 'metro', 'suburban_train'],
            morning_time: '08:30',
            evening_time: '18:00',
            whatsapp_opt_in: false,
            accessibility_pref: 'standard',
            privacy_consent: true,
            updated_at: '2026-12-23T09:50:00+05:30',
          };
          data = url.includes('/auth/signin') ? { auth_mode: 'development_mode', profile: prof } : prof;
        } else if (url.includes('/journeys/')) {
          data = {
            user_uid: 'usr_test_1',
            journeys: [
              {
                id: 1,
                origin: 'Tambaram',
                destination: 'Guindy',
                transport_mode: 'suburban_train',
                departure_time: '08:30',
                route_uid: 'SRR:40096',
                route_code: '40096',
                label: 'Morning',
                is_favourite: true,
                created_at: '2026-12-23T09:50:00+05:30',
              },
            ],
          };
        } else if (url.includes('/network/mode/')) {
          const mode = url.includes('/metro') ? 'metro' : url.includes('/suburban_train') ? 'suburban_train' : 'bus';
          data = {
            transport_mode: mode,
            total_routes_in_gtfs: mode === 'bus' ? 1120 : mode === 'metro' ? 3 : 753,
            total_stops_in_gtfs: mode === 'bus' ? 3831 : mode === 'metro' ? 41 : 388,
            gps_tracking_available: mode === 'bus',
            coverage_note: mode === 'bus' ? 'Live MTC bus positions shown.' : 'Scheduled corridor only; live train GPS unavailable.',
            shapes: [],
            stops: [
              {
                stop_uid: 'SRR:TBM',
                gtfs_stop_id: 'TBM',
                name: 'Tambaram',
                transport_mode: mode,
                latitude: 12.9249,
                longitude: 80.1,
                is_interchange: true,
                source: 'ChennaiGTFS',
              },
            ],
          };
        } else if (url.includes('/corridor/compare')) {
          data = {
            timestamp: '2026-12-23T09:50:00+05:30',
            origin: 'Tambaram',
            destination: 'Guindy',
            departure_time: '08:30',
            comparisons: [
              { mode_key: 'bus', mode_label: 'MTC Bus', available: true, message: 'Direct bus', option: null },
              { mode_key: 'metro', mode_label: 'CMRL Metro', available: false, message: 'No direct CMRL Metro connects Tambaram to Guindy.', option: null },
            ],
          };
        } else if (url.includes('/alerts/whatsapp-send-journey')) {
          data = {
            delivery_state: 'Not Configured',
            delivered: false,
            summary_text: '08:30 Tambaram -> Guindy',
            detail: 'WhatsApp provider credentials are not configured in .env.',
          };
        } else if (url.includes('/crowd-model/health')) {
          data = {
            status: 'READY',
            model_file: 'models/crowd_model.txt',
            model_version: 'crowd_model.txt (LGBMRegressor)',
            num_trees: 600,
            objective: 'regression',
            target: 'load_pct',
            crowd_level_thresholds: { Low: '< 50%', Medium: '50-80%', High: '>= 80%' },
            provenance: 'calibrated_simulated',
            honesty_disclaimer: 'Trained on calibrated estimates.',
            feature_count: 16,
            categorical_features: {},
            numeric_features: ['hour', 'rain_mm_day'],
            feature_mapping: [
              { feature: 'mode', type: 'categorical', source: 'bus/metro/suburban', status: 'verified' },
              { feature: 'rain_mm_day', type: 'numeric', source: 'Open-Meteo live rainfall', status: 'live' },
            ],
            unavailable_features: ['live_onboard_passenger_count'],
          };
        } else if (url.includes('/crowd-model/predictions')) {
          data = {
            prediction_timestamp: '2026-12-23T09:50:00+05:30',
            target_timestamp: '2026-12-23T09:50:00+05:30',
            horizon_hours: 0,
            scenario: 'normal',
            model_version: 'crowd_model.txt (600 trees, LGBMRegressor)',
            provenance: 'calibrated_simulated',
            source_data_timestamps: { weather: null, weather_freshness: 'LIVE', mtc_bus_rt: null, mtc_bus_freshness: 'LIVE', cmrl_alerts: null, suburban_gtfs: null },
            any_stale: false,
            cache_hit: true,
            cache_age_seconds: 1.2,
            total_predictions: 3,
            filtered_count: 3,
            summary_by_mode: {
              bus: { mode: 'bus', lines: ['500P', 'E18'], prediction_count: 181, avg_predicted_load_pct: 58.2, peak_predicted_load_pct: 79.4, peak_stop_name: 'Guindy TVK', peak_line: '500P', peak_crowd_level: 'Medium', data_freshness: 'LIVE', provenance: 'calibrated_simulated' },
              metro: { mode: 'metro', lines: ['L1_Blue', 'L2_Green'], prediction_count: 108, avg_predicted_load_pct: 46.1, peak_predicted_load_pct: 68.0, peak_stop_name: 'Chennai Central', peak_line: 'L1_Blue', peak_crowd_level: 'Medium', data_freshness: 'HISTORICAL', provenance: 'calibrated_simulated' },
              suburban: { mode: 'suburban', lines: ['South Line TBM-CGL'], prediction_count: 22, avg_predicted_load_pct: 62.0, peak_predicted_load_pct: 82.1, peak_stop_name: 'Tambaram', peak_line: 'South Line TBM-CGL', peak_crowd_level: 'High', data_freshness: 'HISTORICAL', provenance: 'calibrated_simulated' },
            },
            unavailable_features: ['live_onboard_passenger_count'],
            predictions: [
              {
                mode: 'bus',
                line: '500P',
                direction: 'Chengalpattu -> Broadway',
                stop_id: 'TBM_01',
                stop_name: 'Tambaram',
                stop_seq: 5,
                latitude: 12.9249,
                longitude: 80.1,
                predicted_load_pct: 61.5,
                crowd_level: 'Medium',
                services_in_hour: 4,
                capacity_per_hour: 288,
                live_active_buses: 12,
                prediction_timestamp: '2026-12-23T09:50:00+05:30',
                source_data_timestamp: '2026-12-23T09:49:00+05:30',
                data_freshness: 'LIVE',
                is_stale: false,
                model_version: 'crowd_model.txt (600 trees, LGBMRegressor)',
                provenance: 'calibrated_simulated',
                uncertainty_note: 'Deterministic point estimate',
                input_sources: { weather: 'LIVE (0.0 mm)', service: 'live_mtc_gps', event_nearby: false },
              },
            ],
          };
        } else if (url.includes('/health')) {
          data = {
            status: 'ok',
            last_updated: '2026-12-20T17:10:00+05:30',
            freshness_status: 'LIVE',
            counts: { routes: 1876, stops: 4513, tracked_mtc_buses: 2415 },
            scenario: { scenario: 'normal', is_simulated: false, load_guard_max_occupancy_pct: 65, label: 'Normal Live Conditions' },
          };
        } else if (url.includes('/routes')) {
          data = {
            routes: [
              {
                route_uid: 'SRR:SUB-1',
                gtfs_route_id: 'SUB-1',
                short_name: 'MSB-TBM',
                long_name: 'Chennai Beach – Tambaram Suburban',
                transport_mode: 'suburban_train',
                assumed_capacity: 1200,
                capacity_basis: 'assumed_standard',
                color_hex: '#FACC15',
                source: 'ChennaiGTFS',
              },
            ],
          };
        } else if (url.includes('/stops')) {
          data = {
            stops: [
              {
                stop_uid: 'SRR:TBM',
                gtfs_stop_id: 'TBM',
                name: 'Tambaram',
                transport_mode: 'suburban_train',
                latitude: 12.9249,
                longitude: 80.1,
                source: 'ChennaiGTFS',
              },
            ],
          };
        } else if (url.includes('/alerts')) {
          data = {
            alerts: [],
            freshness_status: 'LIVE',
            preferences: {
              whatsapp_pre_trip_enabled: false,
              crowd_surge_enabled: true,
              rain_event_enabled: true,
              auto_multimodal_enabled: true,
              departure_reminders_enabled: true,
              route_disruption_enabled: true,
              morning_departure: '08:30',
              evening_departure: '18:00',
              whatsapp_opt_in: false,
              whatsapp_consent_ts: null,
              alerts_sent_today: 0,
              daily_limit: 3,
              whatsapp_status: 'Not Configured',
              whatsapp_configured: false,
              whatsapp_note: 'No credentials configured.',
            },
          };
        } else if (url.includes('/recommendations')) {
          const option = {
              option_type: 'primary',
              route_uid: 'SRR:SUB-1',
              route_code: 'MSB-TBM',
              route_name: 'Chennai Beach – Tambaram Suburban',
              transport_mode: 'suburban_train',
              origin_stop_name: 'Tambaram',
              suggested_departure: '08:35',
              estimated_travel_min: 22,
              expected_wait_min: 5,
              transfer_count: 0,
              crowd_pressure_index: 54.0,
              estimated_occupancy_pct: 52.0,
              projected_occupancy_after_redirect_pct: 54.1,
              crowd_level: 'moderate',
              objective_score_j: 0.34,
              load_guard_passed: true,
              load_guard_note: 'Within cap.',
              measurement_type: 'estimated',
              freshness_status: 'ESTIMATED',
              confidence: 0.68,
              last_updated: '2026-12-20T17:10:00+05:30',
              explanation: 'Estimated from CMRL hourly profile & GTFS.',
            };
          data = {
            origin: 'Tambaram',
            destination: 'Guindy',
            departure_time: '08:30',
            preference: 'least_crowded',
            scenario: 'normal',
            weights_used: { w1_time: 0.35, w2_crowd: 0.4, w3_reliability: 0.15, w4_transfer: 0.1 },
            load_guard_threshold_pct: 65,
            redirected_batch_evaluated: 25,
            anti_herding_note: 'Anti-herding active.',
            stability_applied: false,
            stability_note: 'Stable.',
            has_viable_alternative: true,
            honest_status_message: 'Alternative available.',
crowd_relief: {
              requested_time: '08:30',
              crowded_service: { ...option, route_code: '18A', combo_mode: null, transport_mode: 'bus', suggested_departure: '08:31', estimated_occupancy_pct: 104, crowd_level: 'very_high' },
              calmer_options: [{ occupancy_change_pct: -57, option: { ...option, route_code: '21G', combo_mode: null, transport_mode: 'bus', suggested_departure: '08:36', estimated_occupancy_pct: 47, crowd_level: 'low' } }],
              better_times: [],
              avoid: [],
              message: 'Take one of these calmer services instead.',
            },
            primary_decision: option,
            alternatives: [],
          };
        } else if (url.includes('/reviews')) {
          data = {
            reviews: [],
            accuracy_summary: { total_rated: 0, as_predicted_count: 0, higher_count: 0, lower_count: 0, accuracy_pct: null },
            freshness_status: 'LIVE',
          };
        } else if (url.includes('/journey/services')) {
          if (url.includes('mode=metro') && url.includes('Tambaram')) {
            data = {
              timestamp: '2026-12-23T13:15:00+05:30',
              origin: 'Tambaram',
              destination: 'Guindy',
              transport_mode: 'metro',
              available: false,
              message: 'No matching service currently available.',
              services: [],
              selected_service: null,
              upcoming_departures: [],
              crowd_prediction: null,
            };
          } else {
            data = {
              timestamp: '2026-12-23T13:15:00+05:30',
              origin: 'Tambaram',
              destination: 'Guindy',
              transport_mode: 'suburban_train',
              available: true,
              message: '1 matching suburban train service(s) found.',
              services: [
                {
                  route_uid: 'SRR:40096',
                  route_short_name: '40096',
                  route_long_name: 'TBM-MSB',
                  transport_mode: 'suburban_train',
                  origin_stop_uid: 'SRR:TBM',
                  origin_stop_name: 'TAMBARAM',
                  destination_stop_uid: 'SRR:GDY',
                  destination_stop_name: 'GUINDY',
                  direction: 'TBM-MSB',
                  stop_hops: 5,
                  estimated_duration_min: 18,
                  next_departure: '13:25',
                  estimated_arrival: '13:43',
                },
              ],
              selected_service: {
                route_uid: 'SRR:40096',
                route_short_name: '40096',
                route_long_name: 'TBM-MSB',
                transport_mode: 'suburban_train',
                origin_stop_uid: 'SRR:TBM',
                origin_stop_name: 'TAMBARAM',
                destination_stop_uid: 'SRR:GDY',
                destination_stop_name: 'GUINDY',
                direction: 'TBM-MSB',
                stop_hops: 5,
                estimated_duration_min: 18,
                next_departure: '13:25',
                estimated_arrival: '13:43',
              },
              upcoming_departures: [
                {
                  route_uid: 'SRR:40096',
                  route_short_name: '40096',
                  headsign: 'TBM-MSB',
                  departure_time: '13:25',
                  arrival_time: '13:43',
                  transport_mode: 'suburban_train',
                  freshness_status: 'HISTORICAL',
                  source: 'ChennaiGTFS Schedule',
                },
              ],
              crowd_prediction: {
                predicted_load_pct: 41.2,
                crowd_level: 'Low',
                associated_stop: 'TAMBARAM',
                associated_service: '40096 — TBM-MSB',
                prediction_timestamp: '2026-12-23T13:15:00+05:30',
                horizon_minutes: 15,
                data_freshness: 'HISTORICAL',
                confidence: '68%',
                provenance: 'service_corridor_estimate',
              },
            };
          }
        } else if (url.includes('/departures')) {
          data = {
            freshness_status: 'LIVE',
            last_updated: '2026-12-23T11:30:00+05:30',
            departures: [
              {
                type: 'gtfs_scheduled',
                freshness_status: 'HISTORICAL',
                transport_mode: 'suburban_train',
                route_uid: 'SRR:SUB-1',
                route_short_name: 'MSB-TBM',
                stop_name: 'Tambaram',
                departure_time: '08:40',
              },
            ],
          };
        } else if (url.includes('/xray/')) {
          const train = vehicleOf([28, 35, 44, 61]);
          const other = { ...vehicleOf([20, 30, 40, 50]), id: 'suburban_train:2:23', code: '40122' };
          data = {
            mode: 'suburban_train',
            shown_time: '2026-12-23T13:15:00+05:30',
            total: 2,
            vehicles: [train, other],
            selected: url.includes('vehicle=suburban_train%3A2') ? other : train,
          };
        } else if (url.includes('/crowd/heatmap')) {
          data = {
            horizon_minutes: 15,
            generated_at: '2026-12-23T09:50:00+05:30',
            source: 'ChennaiGTFS + Reclaim',
            freshness_status: 'ESTIMATED',
            data_type: 'predicted',
            scenario: { scenario: 'normal', is_simulated: false, load_guard_max_occupancy_pct: 65, label: 'Normal Live Conditions' },
            stops: [
              {
                stop_uid: 'SRR:TBM',
                stop_name: 'Tambaram',
                route_uid: 'SRR:SUB-1',
                route_short_name: 'MSB-TBM',
                route_long_name: 'Chennai Beach – Tambaram',
                transport_mode: 'suburban_train',
                latitude: 12.9249,
                longitude: 80.1,
                crowd_pressure_index: 54,
                estimated_occupancy_pct: 52,
                waiting_passengers_p: 45,
                crowd_level: 'moderate',
                predicted_delay_seconds: 120,
                measurement_type: 'estimated',
                freshness_status: 'ESTIMATED',
                confidence: 0.72,
                last_updated: '2026-12-23T09:50:00+05:30',
              },
            ],
            route_shapes: [],
            bunching_hotspots: [],
            active_incidents: [],
            crowd_model_summary: {
              bus: {
                mode: 'bus',
                lines: ['500P', 'E18'],
                prediction_count: 181,
                avg_predicted_load_pct: 58.2,
                peak_predicted_load_pct: 79.4,
                peak_stop_name: 'Guindy TVK',
                peak_line: '500P',
                peak_crowd_level: 'Medium',
                data_freshness: 'LIVE',
                provenance: 'calibrated_simulated',
              },
            },
            crowd_model_stops: [
              {
                mode: 'bus',
                line: '500P',
                direction: 'Chengalpattu -> Broadway',
                stop_id: 'TBM_01',
                stop_name: 'Tambaram',
                stop_seq: 5,
                latitude: 12.9249,
                longitude: 80.1,
                predicted_load_pct: 61.5,
                crowd_level: 'Medium',
                services_in_hour: 4,
                capacity_per_hour: 288,
                live_active_buses: 12,
                prediction_timestamp: '2026-12-23T09:50:00+05:30',
                source_data_timestamp: '2026-12-23T09:49:00+05:30',
                data_freshness: 'LIVE',
                is_stale: false,
                model_version: 'crowd_model.txt (600 trees, LGBMRegressor)',
                provenance: 'calibrated_simulated',
                uncertainty_note: 'Deterministic point estimate',
                input_sources: { weather: 'LIVE (0.0 mm)', service: 'live_mtc_gps', event_nearby: false },
              },
            ],
            crowd_model_meta: {
              model_version: 'crowd_model.txt (600 trees, LGBMRegressor)',
              provenance: 'calibrated_simulated',
              any_stale: false,
              cache_hit: true,
              prediction_timestamp: '2026-12-23T09:50:00+05:30',
            },
          };
        } else if (url.includes('/vehicles/live')) {
          data = { freshness_status: 'CACHED', last_updated: null, source: 'MTC RT', vehicles: [] };
        } else if (url.includes('/data-sources/status')) {
          data = { generated_at: '2026-12-23T09:50:00+05:30', sources: [] };
        } else if (url.includes('/model/status')) {
          data = {
            overall_status: 'TRAINED',
            models_by_task: {},
            drift: { status: 'OK', drift_pct: 0, note: 'No drift' },
            record_counts: {
              routes: 1876,
              stops: 4513,
              trips: 12000,
              vehicle_observations: 2415,
              trip_updates: 1800,
              traffic_observations: 420,
              weather_observations: 40,
              ridership_observations: 12,
              passenger_feedback: 5,
            },
          };
        } else if (url.includes('/model/metrics')) {
          data = { metrics: [] };
        } else if (url.includes('/model/training-runs')) {
          data = [];
        } else if (url.includes('/forecast')) {
          data = { points: [], source: 'predicted', measurement_status: 'ESTIMATED', confidence: 'medium' };
        } else if (url.includes('/sim/compare')) {
          data = { worked_scenario: { cases: [] }, monte_carlo_100: { results: [] }, quantile_model_report: null };
        } else if (url.includes('/weather')) {
          data = {
            timestamp: '2026-12-23T11:30:00+05:30',
            open_meteo_status: 'LIVE',
            reclaim_stations_status: 'LIVE',
            weather_freshness: 'LIVE',
            source_name: 'Open-Meteo + Reclaim Chennai Weather Stations',
            openweather_configured: false,
            api_key_required_for_base_weather: false,
            api_note: 'Zero API key needed.',
            current: {
              temperature_c: 29.0,
              feels_like_c: 31.2,
              humidity_pct: 60,
              wind_speed_kmh: 12.4,
              rain_mm: 0.0,
              station_precip_mm: 0.0,
              rain_probability_pct: 10,
              condition: 'Clear Sky',
              chennai_avg_aqi: 145,
              observed_at: '2026-12-23T11:30',
            },
            weather_impact: {
              has_rain_warning: false,
              level: 'low',
              headline: 'Dry conditions for Chennai transit',
              advice: 'No current rainfall disruption observed.',
            },
            hourly_forecast: [
              { time: '12:00', temp_c: 30.0, rain_mm: 0.0, rain_prob_pct: 10, wind_kmh: 13.0, condition: 'Clear Sky' },
            ],
            daily_forecast: [
              { date: '2026-12-23', temp_max_c: 31.0, temp_min_c: 24.0, rain_sum_mm: 0.0, rain_prob_max_pct: 15, condition: 'Clear Sky' },
            ],
            chennai_stations: [
              {
                name: 'Guindy',
                source: 'RIMES',
                condition_text: 'Clear',
                temp_c: 29.4,
                humidity: 61,
                precip_mm: 0.0,
                wind_kph: 11.0,
                aqi_in: 120,
                latitude: 13.0067,
                longitude: 80.2206,
                updated_at: '2026-12-23T11:20:00+05:30',
              },
            ],
          };
        } else if (url.includes('/buses/intelligence')) {
          data = {
            dwell_summary: { active_dwell_stops: 1619, median_dwell_sec: 42, top_busy_stops: [] },
            bunching: { total_pairs: 100, total_bunched: 10, hotspots: [], recent_pairs: [], top_bunched_routes: [] },
            fleet_breakdown: [],
            incidents: [],
            speeds_median_kmph: 19.1,
          };
        } else if (url.includes('/disruption/metering')) {
          data = {
            metering: { stranded_total: 1100, total_spare_per_min: 37, estimated_clear_minutes: 29.7, backups: [] },
            nearby_reach: [],
          };
        } else if (url.includes('/events/release')) {
          data = { attendees: 20000, total_transit_riders: 8000, peak_arrivals_per_min: 266.7, series: [] };
        }
        return Promise.resolve(new Response(JSON.stringify(data), { status: 200 }));
      }),
    );
  });

  it('signs in cleanly and navigates Explore, Crowd Map, Coach X-Ray, My Commute, Alerts & Profile', async () => {
    render(<App />);
    expect(await screen.findByText(/Welcome to CommutePulse/i)).toBeInTheDocument();
    expect(screen.getByText(/Your everyday journey, made smarter\./i)).toBeInTheDocument();
    expect(screen.queryByText(/Development-Mode|Send email alert|Optional Commute|I agree to store|CMRL Metro ·/i)).not.toBeInTheDocument();

    // Log in is shown first; a new commuter switches to sign up
    expect(screen.getByRole('button', { name: 'Log In' })).toBeInTheDocument();
    expect(screen.queryByText(/OTP/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Sign up' }));
    fireEvent.change(screen.getByPlaceholderText(/e\.g\., Nayani R\./i), { target: { value: 'Karthik Rajan' } });
    fireEvent.change(screen.getByPlaceholderText(/\+91 98400 00000/i), { target: { value: '+91 98400 12345' } });
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'short' } });
    fireEvent.click(screen.getByRole('button', { name: 'Continue' }));
    expect(screen.getByRole('alert')).toHaveTextContent('at least 8 characters');
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'calm-ride-42' } });
    fireEvent.click(screen.getByRole('button', { name: 'Continue' }));

    // The second step asks about the usual commute and can be skipped
    expect(await screen.findByText('Step 2 of 2')).toBeInTheDocument();
    expect(screen.getByLabelText('Home area')).toHaveValue('Tambaram');
    fireEvent.click(screen.getByRole('button', { name: 'Skip for now' }));

    expect(await screen.findByText(/Your city\. Your next move\./i)).toBeInTheDocument();
    expect(screen.queryByText(/^Chennai Weather$/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Are you on this ride\?/i)).not.toBeInTheDocument();

    // The planner starts blank with placeholders, then shows crowd advice once a trip is planned
    const from = screen.getByLabelText('Starting location');
    const to = screen.getByLabelText('Destination');
    expect(from).toHaveValue('');
    expect(to).toHaveValue('');
    expect(from).toHaveAttribute('placeholder', 'Starting stop, e.g. Tambaram');
    fireEvent.change(from, { target: { value: 'Tambaram' } });
    fireEvent.change(to, { target: { value: 'Guindy' } });
    fireEvent.click(screen.getByRole('button', { name: /Plan My Journey/i }));
    expect(await screen.findByText(/Crowded: Bus 18A at 08:31/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Take this: Bus 21G at 08:36/i })).toBeInTheDocument();
    expect(screen.getByText(/No clearly calmer time/i)).toBeInTheDocument();

    openPage('Crowd Map');
    expect(await screen.findByText(/Chennai Live Transit Atlas/i)).toBeInTheDocument();
    expect(await screen.findByText(/cannot show the live map/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^BUS$/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^METRO$/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^SUBURBAN TRAIN$/i })).toBeInTheDocument();
    expect(screen.getByText(/TIME YOUR JOURNEY/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Compare Modes/i }));
    expect(await screen.findByText(/Compare Alternate Modes/i)).toBeInTheDocument();

    openPage('Coach X-Ray');
    expect(await screen.findByText(/^The crowd X-Ray$/i)).toBeInTheDocument();
    expect(await screen.findByText(/Most Free: Coach 1 — 28% full/i)).toBeInTheDocument();
    expect(screen.getByRole('img', { name: /^Coach 4: about 61% full$/i })).toBeInTheDocument();
    expect(await screen.findByText(/^TAMBARAM · 40096 — TBM-MSB$/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /^40122/i }));
    expect(await screen.findByText(/Most Free: Coach 1 — 20% full/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /^Metro$/i }));
    expect(await screen.findByText(/No matching service currently available\./i)).toBeInTheDocument();

    openPage('My Commute');

    openPage('Alerts');
    expect(await screen.findByRole('heading', { name: /^Alerts$/i })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /WhatsApp/i })).not.toBeInTheDocument();

    openPage('Profile');
    expect(await screen.findByRole('heading', { name: /^Profile$/i })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /^Diagnostics$/i }));
    expect(await screen.findByText(/Exact 16 Input Features/i)).toBeInTheDocument();
    expect(await screen.findByText(/Live Predictions \(3 stops\)/i)).toBeInTheDocument();
  });
});
