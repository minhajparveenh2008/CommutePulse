# CommutePulse – Training Datasets (Team WayFinders, CMR Hackfest 4.0)

## What is in this folder

| File | What it is |
|---|---|
| `raw/metro_cmrl_2026-12-17.json` | **Real** Chennai Metro data for Wed 17 Dec 2026: entries per hour, entries per station (3 lines, 54 stations), peak-hour load between stations (PHPDT) |
| `raw/bus_mtc.json` | **Real** MTC data: crowding index by hour, buses on road by hour, low-floor share, and real stops + trips per hour for routes **E18** and **500P** |
| `raw/suburban_sr_oct2026.json` | **Real** passengers/day at the 11 stations Tambaram → Chengalpattu (Oct 2026) |
| `generate_datasets.py` | Builds the training data from the raw files |
| `train_model.py` | Trains the LightGBM model and compares it with a simple baseline |
| `data/metro.csv.gz` | 250,344 rows – 54 stations, both directions, every service hour, 1 Aug – 30 Nov 2026 |
| `data/bus.csv.gz` | 327,936 rows – 104 stops on E18 and 500P, both directions |
| `data/suburban.csv.gz` | 55,550 rows – 11 stations, both directions |
| `data/bus_stops.csv` | Bus stops with latitude/longitude (for the heatmap) |
| `models/crowd_model.txt` | The trained model |

## Important: real vs generated

- **Real:** the hourly shape of travel, how busy each station is, the metro peak-hour loads, bus stops, bus trips per hour.
- **Generated:** the 122 days of rows. They use the real numbers as a "normal weekday" and add weekends, holidays, rain, events and random variation. Nobody published stop-by-stop hourly counts for buses or suburban trains, so these rows are **estimates**, not measurements.
- So the model's accuracy on this data shows it **learns the pattern correctly**. It does **not** prove real-world accuracy. Real accuracy comes later from user reviews (the Review page).

## One row = one stop, one direction, one hour, one day

| Column | Meaning |
|---|---|
| date, hour, day_of_week, month | when |
| is_weekend, is_holiday, is_festival_eve | calendar |
| rain_mm_day, is_raining | weather (generated) |
| event_nearby | 1 if a crowd event is at this stop in this hour (generated) |
| mode, line, direction | metro / bus / suburban, which line, which way |
| stop_seq, stop_id, stop_name, lat, lon | which stop (lat/lon only for bus) |
| services_in_hour | trains or buses in that hour |
| low_floor_trips | bus only – low-floor (wheelchair-friendly) trips that hour |
| boardings, alightings | people getting on / off |
| onboard_load | people on the vehicle **after leaving** this stop = before + on − off |
| capacity_per_hour | services × comfortable capacity per vehicle |
| **load_pct** | onboard_load ÷ capacity × 100 → **what the model predicts** |
| crowd_level | Low (< 50%), Medium (50–80%), High (≥ 80%) |

**Do not use** boardings, alightings or onboard_load as model inputs – they are the answer.

## Assumptions (all in one block at the top of `generate_datasets.py`)

- Comfortable capacity: metro train 1,000; suburban 12-car EMU 2,400; bus 72.
- Trains per hour: metro 10 peak / 6 normal / 4 early-late (Orange line 60% of that); Tambaram–Chengalpattu 4 / 2 / 1.
- Suburban and bus use the metro's hourly travel pattern (no hourly data exists for them).
- Bus: at crowding index 1 the busiest point of a trip is 55% full.
- Weekend demand 80% (Sat) / 65% (Sun); holidays 55%; rain +5–10%; events +60% at one stop; Deepavali eve +40% at terminals.
- Orange line evening return trips mirror the morning (only one direction was published).

## Results (python train_model.py)

Trained on Aug–Oct, tested on November (unseen):

| | Error (load-% points) | Crowd level correct | "High" caught |
|---|---|---|---|
| Baseline (historical average) | 2.37 | 96.6% | 83.2% |
| LightGBM | 2.19 | 96.8% | 86.7% |
| LightGBM, rain/event/festival hours only | 2.63 | 94.3% | 75.0% (baseline 59.7%) |

The model's gain over the baseline is largest in unusual hours (rain, events). That is the main point of using ML here.

## What the real data says

- Only the Blue Line's central section (Central → Government Estate, 9–10 am) passes 100% of comfortable capacity. Green and Orange line peaks stay under 31%.
- Suburban: the Tambaram end is the most crowded (morning towards Beach, evening towards Chengalpattu).
- Bus: 500P and E18 are fullest at 9 am and 6–7 pm, matching the city crowding index.

## Sources
- Chennai Metro Rail – Commuters Data (PHPDT, hourly and station data): https://commuters-data.chennaimetrorail.org/phpdt
- reclaim.city MTC data (credit required): https://mtc.reclaimchennai.city/
- Southern Railway press release 598A/2026-27, 04.12.2026: https://sr.indianrailways.gov.in/documents/press-release/preview/1218
