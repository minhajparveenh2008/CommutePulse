"""
CommutePulse - train the crowd prediction model (one model for all 3 modes)

Steps:
  1. Load data/metro.csv.gz, data/bus.csv.gz, data/suburban.csv.gz into one table.
  2. Split by DATE: Aug-Oct = training, November = testing (the model never sees November).
  3. Baseline: "average load % for this stop, direction, hour and weekday/weekend" from training data.
  4. LightGBM model: predicts load % from the inputs below.
  5. Compare both on November: error in load %, and how often the crowd level (Low/Medium/High) is right.
  6. Save the model to models/crowd_model.txt.

Inputs (features) - things we KNOW BEFORE the trip:
  mode, line, direction, stop_id, stop_seq, hour, day_of_week, is_weekend, is_holiday,
  is_festival_eve, month, rain_mm_day, is_raining, event_nearby, services_in_hour, capacity_per_hour
NOT used as inputs: boardings, alightings, onboard_load (they ARE the answer -> would be cheating).

Run:  python train_model.py
"""
import os
import numpy as np
import pandas as pd
import lightgbm as lgb

HERE = os.path.dirname(os.path.abspath(__file__))
os.makedirs(os.path.join(HERE, "models"), exist_ok=True)

CAT = ["mode", "line", "direction", "stop_id"]
NUM = ["stop_seq", "hour", "day_of_week", "is_weekend", "is_holiday", "is_festival_eve", "month",
       "rain_mm_day", "is_raining", "event_nearby", "services_in_hour", "capacity_per_hour"]
TARGET = "load_pct"

def level(p):
    return np.where(p < 50, "Low", np.where(p < 80, "Medium", "High"))

df = pd.concat([pd.read_csv(os.path.join(HERE, "data", f"{m}.csv.gz")) for m in ("metro", "bus", "suburban")],
               ignore_index=True)
for c in CAT:
    df[c] = df[c].astype("category")

train = df[df.date < "2026-11-01"]
test = df[df.date >= "2026-11-01"]
print(f"rows: train {len(train):,}  test {len(test):,}")

# --- baseline: historical average ---------------------------------------------------
keys = ["line", "direction", "stop_id", "hour", "is_weekend"]
avg = train.groupby(keys, observed=True)[TARGET].mean().rename("baseline").reset_index()
tb = test.merge(avg, on=keys, how="left")
tb["baseline"] = tb["baseline"].fillna(train[TARGET].mean())

# --- LightGBM -----------------------------------------------------------------------
X_tr, y_tr = train[CAT + NUM], train[TARGET]
X_te, y_te = test[CAT + NUM], test[TARGET]
model = lgb.LGBMRegressor(n_estimators=600, learning_rate=0.05, num_leaves=63,
                          min_child_samples=50, subsample=0.8, subsample_freq=1,
                          colsample_bytree=0.9, verbose=-1, random_state=42)
model.fit(X_tr, y_tr)
pred = np.clip(model.predict(X_te), 0, None)

def report(name, p, y, lv):
    mae = np.mean(np.abs(p - y))
    acc = np.mean(level(p) == lv)
    hi = lv == "High"
    hi_recall = np.mean(level(p)[hi] == "High") if hi.any() else float("nan")
    print(f"{name:10s}  MAE = {mae:5.2f} load-% points | crowd level correct = {acc*100:5.1f}% | "
          f"'High' caught = {hi_recall*100:5.1f}%")

print("\nNovember (unseen) results:")
report("Baseline", tb["baseline"].values, tb[TARGET].values, tb["crowd_level"].values)
report("LightGBM", pred, y_te.values, test["crowd_level"].values)

print("\nLightGBM by mode:")
for m in ("metro", "bus", "suburban"):
    k = (test["mode"] == m).values
    report(m, pred[k], y_te.values[k], test["crowd_level"].values[k])

# rainy / event hours are where the baseline should struggle
k = (test["is_raining"].eq(1) | test["event_nearby"].eq(1) | test["is_festival_eve"].eq(1)).values
print("\nOnly rain / event / festival-eve hours:")
report("Baseline", tb["baseline"].values[k], y_te.values[k], test["crowd_level"].values[k])
report("LightGBM", pred[k], y_te.values[k], test["crowd_level"].values[k])

imp = pd.Series(model.booster_.feature_importance("gain"), index=CAT + NUM).sort_values(ascending=False)
print("\nWhat the model relies on most:\n", (imp / imp.sum() * 100).round(1).head(8).to_string())

model.booster_.save_model(os.path.join(HERE, "models", "crowd_model.txt"))
print("\nSaved models/crowd_model.txt")
