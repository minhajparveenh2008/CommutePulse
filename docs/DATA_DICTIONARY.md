# CommutePulse Data Dictionary (21 SQLAlchemy Tables)

All timestamps are normalized to `Asia/Kolkata` (`+05:30`) or stored timezone-aware UTC and rendered in `Asia/Kolkata`.

1. **`transport_agencies`**: `agency_uid`, `name`, `transport_mode` (`bus|metro|suburban_train`), `timezone_str`, `url`, `source`, `retrieved_at`.
2. **`routes`**: `route_uid` (e.g. `MTC:21G`, `CMRL:Blue`, `SRR:40001`), `gtfs_route_id`, `agency_uid`, `short_name`, `long_name`, `transport_mode`, `route_type`, `assumed_capacity`, `capacity_basis`, `color_hex`, `source`, `data_provenance`, `measurement_type`, `retrieved_at`.
3. **`stops`**: `stop_uid`, `gtfs_stop_id`, `agency_uid`, `transport_mode`, `name`, `latitude`, `longitude`, `location_type`, `parent_station`, `source`, `measurement_type`, `retrieved_at`.
4. **`trips`**: `trip_uid`, `gtfs_trip_id`, `route_uid`, `service_id`, `direction_id`, `shape_id`, `headsign`, `transport_mode`, `source`, `retrieved_at`.
5. **`stop_times`**: `trip_uid`, `stop_uid`, `stop_sequence`, `arrival_time`, `departure_time`, `timepoint`, `source`.
6. **`route_shapes`**: `shape_uid`, `route_uid`, `transport_mode`, `pt_sequence`, `latitude`, `longitude`, `source`.
7. **`vehicles`**: `vehicle_uid`, `transport_mode`, `route_uid`, `service_type`, `is_ac`, `is_electric`, `is_low_floor`, `assumed_capacity`, `capacity_basis`, `coach_count`, `source`, `updated_at`.
8. **`vehicle_observations`**: `vehicle_uid`, `route_uid`, `trip_uid`, `transport_mode`, `latitude`, `longitude`, `bearing`, `speed_mps`, `current_status`, `source`, `source_timestamp`, `retrieved_at`, `data_provenance`, `measurement_type` (`actual`), `freshness_status` (`LIVE|CACHED`).
9. **`trip_updates`**: `trip_uid`, `route_uid`, `vehicle_uid`, `stop_uid`, `stop_sequence`, `predicted_arrival_ts`, `delay_seconds`, `schedule_relationship`, `source`, `source_timestamp`, `retrieved_at`, `measurement_type`, `freshness_status`.
10. **`ridership_observations`**: `transport_mode`, `agency_uid`, `period_label`, `granularity` (`monthly_aggregate|annual_aggregate|hourly_profile`), `passenger_count`, `metric_name`, `breakdown_json`, `source`, `measurement_type` (`historical`), `retrieved_at`.
11. **`weather_observations`**: `source`, `source_timestamp`, `retrieved_at`, `latitude`, `longitude`, `condition`, `temperature_c`, `humidity_pct`, `rainfall_mm`, `precipitation_mm`, `weather_code`, `measurement_type`, `freshness_status`.
12. **`traffic_observations`**: `segment_id`, `from_stop`, `to_stop`, `latitude`, `longitude`, `length_m`, `speed_kmph_now`, `speed_kmph_typical`, `free_flow_kmph`, `buses_last_hour`, `congestion`, `source`, `source_timestamp`, `retrieved_at`, `measurement_type`, `freshness_status`.
13. **`event_observations`**: `external_id`, `event_type`, `title`, `description`, `place`, `latitude`, `longitude`, `severity`, `affected_routes_json`, `status`, `source`, `source_url`, `source_timestamp`, `retrieved_at`, `measurement_type`.
14. **`passenger_feedback`**: `transport_mode`, `route_uid`, `stop_uid`, `observation_time`, `crowd_rating` (`low|moderate|high|very_high`), `comment`, `signal_type` (`ordinal_commuter_feedback`), `created_at`.
15. **`crowd_predictions`**: `created_at`, `route_uid`, `stop_uid`, `transport_mode`, `horizon_minutes`, `crowd_pressure_index`, `predicted_delay_seconds`, `predicted_speed_kmph`, `estimated_occupancy_pct`, `crowd_level`, `measurement_type` (`estimated|simulated`), `confidence`, `model_version`, `source`.
16. **`model_versions`**: `model_task`, `version`, `algorithm`, `dataset_name`, `training_records`, `val_mae`, `test_mae`, `test_rmse`, `test_r2`, `status`, `deployment_status`, `artifact_path`, `trained_at`, `notes`.
17. **`model_metrics`**: `model_task`, `model_version`, `algorithm`, `split_name`, `mae`, `rmse`, `r2`, `mape_safe`, `sample_count`, `is_real_data`.
18. **`training_runs`**: `model_task`, `started_at`, `finished_at`, `status`, `trigger_reason`, `candidate_version`, `promoted`, `message`.
19. **`alerts`**: `category`, `severity`, `title`, `message`, `route_uid`, `source`, `created_at`, `is_read`.
20. **`notification_preferences`**: `whatsapp_pre_trip_enabled`, `crowd_surge_enabled`, `rain_event_enabled`, `auto_multimodal_enabled`, `departure_reminders_enabled`, `route_disruption_enabled`, `morning_departure`, `evening_departure`, `updated_at`.
21. **`data_source_status`**: `source_name`, `transport_mode`, `data_type`, `endpoint_url`, `fields_available`, `date_range`, `refresh_interval`, `authentication_required`, `license_or_attribution`, `status`, `last_successful_fetch`, `record_count`, `data_quality`, `limitations`, `last_error`.
