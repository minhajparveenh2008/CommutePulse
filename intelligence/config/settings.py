"""Centralized configuration for CommutePulse physics, ML quantiles, balancing, and alerts.
Values marked (assumed) are initial engineering defaults rather than measured field constants.
"""

# Crowd & Load Guard Thresholds (assumed defaults)
THETA_WARN = 0.85            # General crowded warning threshold (85%)
THETA_REDIRECT = 0.70        # Max planned p90 occupancy for redirected trips (70%)
COLOR_GREEN_MAX = 0.60       # Green below 60%
COLOR_ORANGE_MAX = 0.85      # Orange 60-85%, Red above 85%

# Choice & Follow-Rate Assumptions (assumed until fitted on review data)
FOLLOW_MODEL = "fixed"       # "fixed" | "mnl"
FOLLOW_RATE = 0.70           # Share of advised users following recommendation
P_HIGH = 0.90                # Cautious upper follow-rate assumption for told limits
FOLLOW_STRESS = 1.00         # 100% follow stress-test rate
MNL_BETA_TIME = 0.10         # Per extra minute
MNL_BETA_CROWD = 4.00        # Per crowd fraction [0..1]
MNL_BETA_WALK = 0.05         # Per walk minute
MNL_BETA_REC = 1.00          # Recommendation nudge bonus

# Crowding Cost Curve: cost = base * (1 + CROWD_COEF * (load / capacity)^CROWD_EXP)
CROWD_COEF = 0.15
CROWD_EXP = 4

# Stability & Control
DAMPING_ALPHA = 0.30         # Move 30% toward new target share each recompute
HYSTERESIS_MARGIN = 0.10     # Change advice only if cost improves by >=10%
LOCK_MINUTES = 10            # Freeze advice 10 min before departure unless severe
RECOMPUTE_MINUTES = 3        # Engine refresh interval

# Forecast Time Grid
FORECAST_STEP_MIN = 5
HORIZON_MAX_MIN = 120
QUANTILES = (0.10, 0.50, 0.90)

# WhatsApp / Notification Limits
ALERT_MAX_PER_DAY = 3
ALERT_MIN_DELTA = 0.10       # Minimum occupancy delta to trigger surge alert

# Platform Pedestrian Density Limits
# Cited source: Fruin, J. J. (1971), "Pedestrian Planning and Design",
# and Transit Capacity and Quality of Service Manual (TCQSM, 3rd Ed.) Level of Service (LOS).
# LOS C/D boundary ~ 0.72 ped/m2, LOS D/E boundary ~ 1.08 ped/m2, Crush density rho_max = 5.38 ped/m2.
RHO_MAX_PED_PER_M2 = 5.38
RHO_CROWDED_LOS_D = 0.72
RHO_UNSAFE_LOS_E = 1.08
FREE_WALK_SPEED_MPS = 1.34

# Dwell Time Parameters: dwell = t0 + a * boarding + b * alighting (assumed)
DWELL_T0 = 15.0
DWELL_A = 1.2
DWELL_B = 0.8
DWELL_LIVE_T0_S = 10.0       # Page 7 GPS dwell rule: (dwell - 10) / 2
DWELL_LIVE_A_S = 2.0

# Nearby Alternatives & Fairness (Sections 8.3, 8.6, 10)
WALK_SPEED_MS = 1.2          # Assumed walking speed m/s
WALK_BUFFER_S = 60           # Station entry buffer seconds
WALK_CAP_M = 500             # Hard max walking distance cap (meters)
DECAY_M = 300                # Distance decay weight exp(-d / 300)
WORTH_WALK_FACTOR = 2        # Switch only if time saved > 2 * walk_time
MAX_DETOUR_MIN = 15          # Max extra travel time fairness cap
EVENT_TAU_MIN = 30.0         # Event crowd release decay constant tau (minutes)

# Crowd forecast for one service (bus number + departure time)
# Hourly index is REAL MTC data (reclaim.city): share of the day's travel / share of buses on road, 1 = day average.
BUS_CROWD_INDEX_BY_HOUR = (1.38, 0, 0, 0, 0.25, 0.34, 0.43, 0.63, 1.26, 1.89, 1.30, 0.74,
                           0.71, 0.83, 0.85, 0.75, 0.88, 1.18, 1.79, 1.71, 1.16, 0.77, 0.52, 0.28)
BUS_CROWD_INDEX_FLOOR = 0.25   # Night hours have no index (metro closed): assume quiet
BUS_BASE_LOAD_PCT = 55.0       # Fullness of a trip's busiest point at index 1 (assumed, same as the training data)
WEEKEND_FACTOR = {5: 0.80, 6: 0.65}  # Saturday / Sunday demand vs a weekday (assumed)
HOLIDAY_FACTOR = 0.55          # (assumed)
RAIN_BUS_FACTOR = 1.08         # Two-wheeler riders switch to buses in rain (assumed)
RAIN_TRIGGER_MM = 2.0
GAP_WEIGHT = 0.5               # Queue build-up: half of riders arrive steadily, so a long gap means a fuller bus
GAP_FACTOR_RANGE = (0.75, 1.25)  # Limits of the gap effect (assumed)
WAIT_PENALTY_PCT_PER_MIN = 0.5  # When ranking calm options, 10 minutes of waiting counts like 5 points of crowding
POSITION_FACTOR_MIN = 0.30     # Buses are emptier near the start and end of their route; never below this share
MAX_LOAD_PCT = 130.0           # Forecasts are capped at crush load
WHAT_IF_LOAD_FACTOR = {"normal": 1.0, "heavy_rain": 1.15, "chepauk_cricket": 1.15, "service_delay": 1.25}
EVENT_NEAR_FACTOR = 1.60       # Stops next to the stadium during a match (assumed, same as the training data)
EVENT_NEAR_STOPS = ("chepauk", "beach", "triplicane", "central", "government estate")

# Journey search
SEARCH_WINDOW_MIN = 60         # Look at services leaving within this long of the requested time
SEARCH_WINDOW_MAX_MIN = 240    # Widened to this when nothing runs in the first window
TRANSFER_HUBS = ("Guindy", "Alandur", "Tambaram", "Airport", "Chennai Central", "Egmore", "Velachery", "Saidapet",
                 "Broadway", "T.Nagar", "Koyambedu", "Vadapalani", "Adyar", "Anna Nagar", "Chromepet")
NEARBY_STOP_WALK_M = 400       # Also use stops this close to a small stop (for example the one across the junction)
NEARBY_STOP_MAX_MATCHES = 3    # ...but only when the name is one specific stop, not a whole area
TRANSFER_MAX_WALK_M = 600
TRANSFER_BUFFER_MIN = 3        # Spare minutes on top of the walk
TRANSFER_MAX_WAIT_MIN = 30
CONNECTION_MAX_EXTRA_MIN = 25  # A connection may take this much longer than the quickest way to make the trip
CONNECTIONS_PER_MODE = 3
MAX_ALTERNATIVES = 4
BUS_REDIRECT_SHARE = 0.20      # Redirected riders are spread over about 5 buses, not packed into one

# Crowd relief: advice shown when the usual service is forecast crowded
RELIEF_TRIGGER_LEVELS = ("moderate", "high", "very_high")  # Everything above 50% full counts as crowded
RELIEF_TIME_OFFSETS_MIN = (30, 60, 90, 120, 150)  # Shifts tried both earlier and later
RELIEF_MIN_DROP_PCT = 10.0     # When nothing is under 50%, offer services at least this many points calmer
RELIEF_FIRST_HOUR = 5          # Do not suggest departures before 05:00
RELIEF_LAST_HOUR = 22          # ...or after 22:59
RELIEF_MAX_OPTIONS = 4

# Email alerts
EMAIL_CHECK_EVERY_S = 60       # How often saved commutes are checked
EMAIL_SEND_WINDOW_MIN = 10     # An email is still sent this many minutes late (for example after a restart)
EMAIL_REDIRECTED_RIDERS = 25   # Same planning batch as Explore, so the email matches the page

# Crowd Map
MAP_GPS_WINDOW_MIN = 5         # A bus is shown while its last GPS fix is at most this old (they report every 2-3 min)
MAP_GPS_LIVE_S = 360           # Called "live" while the newest report is at most this old (the public feed can pause)
# Real average MTC bus speed by hour, km/h (reclaim.city). Between GPS reports a bus is moved on at a mix of
# its own last speed and this, so it neither freezes nor races.
BUS_SPEED_KMH_BY_HOUR = (30.3, 34.8, 34.9, 34.8, 31.5, 26.2, 24.4, 22.5, 19.8, 18.8, 18.9, 18.8,
                         18.5, 18.9, 19.9, 19.5, 18.3, 17.0, 15.0, 15.5, 17.6, 19.4, 21.9, 26.3)
MAP_BUS_MAX_KMH = 50           # Faster than this between two reports is a GPS jump
MAP_BUS_AHEAD_S = 480          # Road sent ahead of the last report, enough until the next one arrives
MAP_BUS_BEHIND_M = 500         # Road sent behind it, so buses can hold a gap
MAP_PARKED_MOVE_M = 40         # A bus that moved less than this off its route, or at a terminus, is parked
MAP_TERMINUS_M = 150           # This close to either end of the route counts as the terminus
MAP_RUSH_MINUTES = (9 * 60 + 15, 18 * 60 + 15)  # Rush hours offered as buttons on the map; prepared at start
MAP_GAP_NEIGHBOURS = 4          # A train's gap is compared with this many trains before and after it
MAP_KINK_TURN_DEG = 40        # A train track cannot turn this sharply...
MAP_KINK_LEG_M = 120          # ...within this distance, so such a point is a drawing error
MAP_ON_ROUTE_M = 80            # A GPS fix this close to the route shape is snapped onto it
MAP_STATION_SNAP_M = 350       # Rail stations sit this close to their track in the published feed
MAP_STATION_STOP_S = 25        # Time a train is drawn standing at a station (the feed only has whole minutes)
MAP_TRAIN_LOOKAHEAD_MIN = 12   # Trains starting this soon are sent early, so they appear without a refresh

# Coach X-Ray. No Chennai bus or train has a sensor per coach, so the vehicle's own forecast is split over its parts.
METRO_COACHES = 4              # Phase 1 trains
METRO_COACH_M = 22.0           # Coach length; decides which coach stops near which entrance
SUBURBAN_COACHES = 12          # Southern Railway runs 12-coach trains on all Chennai suburban lines since 2025
SUBURBAN_COACH_M = 21.3
XRAY_WALK_M = 45               # Riders spread along the platform about this far from the entrance they used (assumed)
XRAY_ABOARD_KEEP = 0.75        # Share of a coach's crowd still aboard after one more station (assumed)
XRAY_UNEVEN = 0.60             # How strongly door and entrance crowding shows inside the vehicle (assumed)...
XRAY_UNEVEN_WHEN_FULL = 0.25   # ...and how much of it is left at 100% full, when riders must spread out (assumed)
# Bus parts: (row, side, crowding while boarding at the start of the route, crowding once riders moved inside).
# MTC buses have a front and a rear door, both on the left. 1.0 = the bus's average. Assumed values.
BUS_ZONES = (
    ("Front", "left", 1.40, 1.15), ("Front", "right", 1.05, 1.10),
    ("Middle", "left", 0.85, 1.20), ("Middle", "right", 0.55, 1.15),
    ("Rear", "left", 1.30, 0.85), ("Rear", "right", 0.85, 0.55),
)
XRAY_LIST_LIMIT = 40           # Vehicles listed at once; the search box finds the rest

# --- Accounts -------------------------------------------------------------
PASSWORD_MIN_LENGTH: int = 8     # shortest password accepted; the sign up form checks the same number
LOGIN_MAX_TRIES: int = 5         # wrong passwords in a row before an account is paused
LOGIN_PAUSE_MINUTES: int = 5     # how long that pause lasts
