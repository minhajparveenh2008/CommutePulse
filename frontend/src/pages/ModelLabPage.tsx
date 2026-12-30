import { useEffect, useState } from 'react';
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { Activity, AlertCircle, Database, RefreshCw, ShieldCheck } from 'lucide-react';
import { api } from '../services/api';
import type {
  CrowdModelHealthResponse,
  CrowdModelPredictionsResponse,
  DataSourceItem,
  ModelMetricEntry,
  ModelStatusResponse,
  ReviewAccuracySummary,
  SimCompareResponse,
  TrainingRunItem,
} from '../types/commutepulse';

export function ModelLabPage() {
  const [sources, setSources] = useState<DataSourceItem[]>([]);
  const [modelStatus, setModelStatus] = useState<ModelStatusResponse | null>(null);
  const [metrics, setMetrics] = useState<ModelMetricEntry[]>([]);
  const [runs, setRuns] = useState<TrainingRunItem[]>([]);
  const [simCompare, setSimCompare] = useState<SimCompareResponse | null>(null);
  const [reviewAcc, setReviewAcc] = useState<ReviewAccuracySummary | null>(null);
  const [crowdHealth, setCrowdHealth] = useState<CrowdModelHealthResponse | null>(null);
  const [crowdPreds, setCrowdPreds] = useState<CrowdModelPredictionsResponse | null>(null);
  const [cmModeFilter, setCmModeFilter] = useState<'all' | 'bus' | 'metro' | 'suburban'>('all');
  const [adminKey, setAdminKey] = useState('commutepulse-demo-admin-key');

  const [loading, setLoading] = useState(true);
  const [refreshingFeeds, setRefreshingFeeds] = useState(false);
  const [retraining, setRetraining] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadAll = async () => {
    setLoading(true);
    setError(null);
    try {
      const [srcRes, stRes, metRes, runRes, simRes, revRes, cmhRes, cmpRes] = await Promise.all([
        api.getDataSourcesStatus(),
        api.getModelStatus(),
        api.getModelMetrics(),
        api.getTrainingRuns(),
        api.getSimCompare().catch(() => null),
        api.getReviews().catch(() => null),
        api.getCrowdModelHealth().catch(() => null),
        api.getCrowdModelPredictions({ limit: 350 }).catch(() => null),
      ]);
      setSources(srcRes.sources);
      setModelStatus(stRes);
      setMetrics(metRes.metrics);
      setRuns(runRes);
      setSimCompare(simRes);
      setReviewAcc(revRes?.accuracy_summary ?? null);
      setCrowdHealth(cmhRes);
      setCrowdPreds(cmpRes);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load Model Lab.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadAll();
  }, []);

  const handleRefreshFeeds = async () => {
    setRefreshingFeeds(true);
    setNotice(null);
    try {
      const res = await api.refreshDataSources();
      setNotice(`Live feeds refreshed at ${new Date(res.refreshed_at).toLocaleTimeString()}.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Feed refresh failed.');
    } finally {
      setRefreshingFeeds(false);
    }
  };

  const handleRetrain = async () => {
    setRetraining(true);
    setNotice(null);
    setError(null);
    try {
      await api.triggerTraining(adminKey);
      setNotice('Real-data training & label audit completed.');
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Retraining failed.');
    } finally {
      setRetraining(false);
    }
  };

  const c1Metrics = metrics.filter((m) => m.model_task === 'model_c1_delay');
  const c2Metrics = metrics.filter((m) => m.model_task === 'model_c2_speed');
  const modelA = modelStatus?.models_by_task?.model_a_demand;
  const modelC1 = modelStatus?.models_by_task?.model_c1_delay;
  const modelC2 = modelStatus?.models_by_task?.model_c2_speed;

  return (
    <section className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="cp-eyebrow">
            Live Data Provenance & ML Lab
          </p>
          <h1 className="mt-1 text-3xl font-bold tracking-tight sm:text-4xl">Real Sources, Label Audit & Model Lab</h1>
        </div>
        <div className="flex gap-2">
          <button
            type="button"
            disabled={refreshingFeeds}
            onClick={() => void handleRefreshFeeds()}
            className="inline-flex items-center gap-1.5 rounded-full bg-sun px-3 py-1.5 text-[13px] font-bold text-ink disabled:opacity-60"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${refreshingFeeds ? 'animate-spin' : ''}`} />
            Refresh Live Feeds
          </button>
          <button
            type="button"
            onClick={() => void loadAll()}
            className="inline-flex items-center gap-1.5 rounded-full border border-line bg-card px-3 py-1.5 text-[13px] font-bold text-ink"
          >
            <RefreshCw className={`h-3.5 w-3.5 text-moss ${loading ? 'animate-spin' : ''}`} />
            Reload
          </button>
        </div>
      </div>

      {notice && (
        <div className="rounded-2xl border border-moss/40 bg-mint p-3 text-[13px] text-moss">{notice}</div>
      )}
      {error && (
        <div className="rounded-2xl border border-red-500/30 bg-red-50 p-3 text-[13px] text-packed-ink">{error}</div>
      )}

      {/* Database Real Record Counts */}
      {modelStatus && (
        <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
          <div className="rounded-2xl border border-line bg-card p-3.5">
            <div className="text-[11.5px] font-bold uppercase text-ink-muted">Chennai GTFS Network</div>
            <div className="mt-1 text-xl font-bold text-ink">
              {modelStatus.record_counts.routes?.toLocaleString()} routes
            </div>
            <div className="mt-0.5 text-[12.5px] text-ink-muted">
              {modelStatus.record_counts.stops?.toLocaleString()} stops · {modelStatus.record_counts.trips?.toLocaleString()} trips
            </div>
          </div>

          <div className="rounded-2xl border border-line bg-card p-3.5">
            <div className="text-[11.5px] font-bold uppercase text-ink-muted">Live MTC Telemetry</div>
            <div className="mt-1 text-xl font-bold text-moss">
              {modelStatus.record_counts.vehicle_observations?.toLocaleString()} GPS
            </div>
            <div className="mt-0.5 text-[12.5px] text-ink-muted">
              {modelStatus.record_counts.trip_updates?.toLocaleString()} TripUpdate delay rows
            </div>
          </div>

          <div className="rounded-2xl border border-line bg-card p-3.5">
            <div className="text-[11.5px] font-bold uppercase text-ink-muted">Traffic & Weather</div>
            <div className="mt-1 text-xl font-bold text-sky-800">
              {modelStatus.record_counts.traffic_observations?.toLocaleString()} segs
            </div>
            <div className="mt-0.5 text-[12.5px] text-ink-muted">
              {modelStatus.record_counts.weather_observations} weather · {modelStatus.record_counts.ridership_observations} hist
            </div>
          </div>

          <div className="rounded-2xl border border-line bg-card p-3.5">
            <div className="text-[11.5px] font-bold uppercase text-ink-muted">Model A (Stop Demand)</div>
            <div className="mt-1 text-sm font-bold text-high-ink">{modelA?.status ?? 'DATA INSUFFICIENT'}</div>
            <div className="mt-0.5 text-[12.5px] text-ink-muted">
              {modelStatus.record_counts.passenger_feedback} commuter check-ins
            </div>
          </div>
        </div>
      )}

      {/* Honest Model A Label Audit Notice */}
      {modelA && (
        <div className="flex items-start gap-2.5 rounded-3xl border border-orange-500/30 bg-orange-500/10 p-4 text-[13px] text-high-ink">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-high-ink" />
          <div>
            <span className="font-bold uppercase text-high-ink">
              Model A (Stop-Level Passenger Demand): {modelA.status}
            </span>
            <p className="mt-1 text-high-ink">{modelA.notes}</p>
          </div>
        </div>
      )}

      {/* Model C1 (Arrival Delay) & Model C2 (Road Speed) Real Evaluation */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="rounded-3xl border border-line bg-card p-5">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="flex items-center gap-2 text-lg font-bold text-ink">
              <Activity className="h-4 w-4 shrink-0 text-moss" />
              Model C1: MTC Arrival Delay (sec)
            </h2>
            <span className="rounded-full bg-mint px-2.5 py-0.5 text-[11.5px] font-bold text-moss">
              {modelC1?.status ?? 'UNAVAILABLE'} · {modelC1?.training_records?.toLocaleString() ?? 0} real rows
            </span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-[13px] [&_td]:pr-3 [&_th]:pr-3">
              <thead className="border-b border-line text-[11.5px] uppercase text-ink-muted">
                <tr>
                  <th className="py-2">Algorithm</th>
                  <th className="py-2">MAE (s)</th>
                  <th className="py-2">RMSE (s)</th>
                  <th className="py-2">R²</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line text-ink">
                {c1Metrics.map((m, idx) => (
                  <tr key={`${m.algorithm}-${m.split_name}-${idx}`}>
                    <td className="py-2 font-bold text-ink">
                      {m.algorithm}
                      {m.algorithm === modelC1?.algorithm && (
                        <span className="ml-1.5 rounded-full bg-sage px-2 py-0.5 text-[11.5px] text-moss">Selected</span>
                      )}
                    </td>
                    <td className="py-2">{m.mae.toFixed(1)}</td>
                    <td className="py-2">{m.rmse.toFixed(1)}</td>
                    <td className="py-2">{m.r2.toFixed(3)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="rounded-3xl border border-line bg-card p-5">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="flex items-center gap-2 text-lg font-bold text-ink">
              <Activity className="h-4 w-4 shrink-0 text-moss" />
              Model C2: Bus Road Speed (km/h)
            </h2>
            <span className="rounded-full bg-mint px-2.5 py-0.5 text-[11.5px] font-bold text-moss">
              {modelC2?.status ?? 'UNAVAILABLE'} · {modelC2?.training_records ?? 0} real segments
            </span>
          </div>
          <div className="h-44 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={c2Metrics} margin={{ top: 6, right: 8, left: -20, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#DCDDD0" />
                <XAxis dataKey="algorithm" tick={{ fill: '#5F6057', fontSize: 10 }} />
                <YAxis tick={{ fill: '#5F6057', fontSize: 10 }} />
                <Tooltip contentStyle={{ backgroundColor: '#FAF9F5', border: '1px solid #DCDDD0', borderRadius: '12px', fontSize: '12px' }} />
                <Legend wrapperStyle={{ fontSize: '11px' }} />
                <Bar dataKey="mae" name="Test MAE (km/h)" fill="#FACC15" radius={[4, 4, 0, 0]} />
                <Bar dataKey="rmse" name="Test RMSE (km/h)" fill="#38BDF8" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Live crowd_model.txt Adapter Health & 16-Feature Mapping Audit */}
      {crowdHealth && crowdPreds && (
        <div className="space-y-4 rounded-3xl border border-moss/40 bg-card p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <span className="rounded-full bg-sun px-2.5 py-0.5 text-[11.5px] font-bold uppercase text-ink">
                  {crowdHealth.status} · {crowdHealth.num_trees} Trees
                </span>
                <span className="rounded-full bg-orange-500/20 px-2.5 py-0.5 text-[11.5px] font-bold text-high-ink">
                  {crowdHealth.provenance}
                </span>
                {crowdPreds.any_stale && (
                  <span className="rounded-full bg-[#fdf3d3] px-2.5 py-0.5 text-[11.5px] font-bold text-moderate-ink">
                    SOURCE STALE
                  </span>
                )}
              </div>
              <h2 className="mt-1 text-base font-bold text-ink">
                Integrated LightGBM Model (`crowd_model.txt`) · Live Feature Mapping
              </h2>
            </div>
            <span className="text-[12.5px] text-ink-muted">
              Auto-refresh: {crowdHealth.auto_refresh_interval_seconds}s · Cache age: {crowdPreds.cache_age_seconds}s
            </span>
          </div>

          <p className="text-[12.5px] text-ink-soft">{crowdHealth.honesty_disclaimer}</p>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <div className="overflow-x-auto rounded-2xl bg-well p-3">
              <div className="mb-2 text-[12.5px] font-bold uppercase text-moss">Exact 16 Input Features</div>
              <table className="w-full text-left text-[12.5px] [&_td]:pr-3 [&_th]:pr-3">
                <thead className="border-b border-line text-ink-muted">
                  <tr>
                    <th className="py-1">Feature</th>
                    <th className="py-1">Type</th>
                    <th className="py-1">Live Mapping</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line text-ink">
                  {crowdHealth.feature_mapping.map((fm) => (
                    <tr key={fm.feature}>
                      <td className="py-1 font-mono text-ink">{fm.feature}</td>
                      <td className="py-1 text-ink-muted">{fm.type}</td>
                      <td className="py-1 text-ink-soft">{fm.source}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="space-y-3 rounded-2xl bg-well p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-[12.5px] font-bold uppercase text-sky-800">
                  Live Predictions ({crowdPreds.filtered_count} stops)
                </span>
                <div className="flex gap-1">
                  {(['all', 'bus', 'metro', 'suburban'] as const).map((m) => (
                    <button
                      key={m}
                      type="button"
                      onClick={() => setCmModeFilter(m)}
                      className={`rounded-full px-2 py-0.5 text-[11.5px] font-bold uppercase ${
                        cmModeFilter === m ? 'bg-sun text-ink' : 'bg-ink/8 text-ink-soft'
                      }`}
                    >
                      {m}
                    </button>
                  ))}
                </div>
              </div>
              <div className="max-h-60 space-y-1.5 overflow-y-auto pr-1">
                {crowdPreds.predictions
                  .filter((p) => cmModeFilter === 'all' || p.mode === cmModeFilter)
                  .slice(0, 20)
                  .map((p) => (
                    <div key={`${p.line}-${p.direction}-${p.stop_id}`} className="flex items-center justify-between rounded-xl bg-card px-2.5 py-1.5 text-[12.5px]">
                      <div className="min-w-0 pr-2">
                        <div className="truncate font-semibold text-ink">{p.stop_name}</div>
                        <div className="truncate text-[11.5px] text-ink-muted">
                          {p.mode.toUpperCase()} · {p.line} · {p.direction}
                        </div>
                      </div>
                      <div className="shrink-0 text-right">
                        <span className="font-bold text-moss">{p.predicted_load_pct}%</span>
                        <span className="ml-1.5 text-[11.5px] text-ink-soft">{p.crowd_level}</span>
                        <div className="text-[11.5px] text-ink-muted">{p.data_freshness} · {p.provenance}</div>
                      </div>
                    </div>
                  ))}
              </div>
              <div className="rounded-xl border border-moderate/40 bg-[#fdf3d3] p-2.5 text-[11.5px] text-moderate-ink">
                <strong>Unavailable Live Features (never fabricated):</strong>
                <ul className="mt-1 list-disc pl-4">
                  {crowdHealth.unavailable_features.slice(0, 3).map((uf, idx) => (
                    <li key={idx}>{uf}</li>
                  ))}
                </ul>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* LightGBM Quantile Models & 100-Seed Balancing Benchmark (Section 21 & 23) */}
      {simCompare && (
        <div className="space-y-4 rounded-3xl border border-orange-500/30 bg-card p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <span className="rounded-full bg-orange-500/20 px-2.5 py-0.5 text-[11.5px] font-bold uppercase text-high-ink">
                {simCompare.source}
              </span>
              <h2 className="mt-1 text-base font-bold text-ink">
                Quantile LightGBM (p10/p50/p90) &amp; 100-Seed Naive vs Balanced Comparison
              </h2>
            </div>
            {reviewAcc && (
              <span className="rounded-full border border-moss/40 bg-mint px-3 py-1 text-[12.5px] font-bold text-moss">
                Live Review "As Predicted":{' '}
                {reviewAcc.accuracy_pct !== null ? `${reviewAcc.accuracy_pct}%` : 'Awaiting ratings'}
              </span>
            )}
          </div>
          <p className="text-[12.5px] text-ink-muted">{simCompare.disclaimer}</p>

          {simCompare.quantile_model_report && (
            <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
              <div className="rounded-2xl bg-well p-3">
                <div className="text-[11.5px] uppercase text-ink-muted">Quantile Test MAE (p50)</div>
                <div className="text-lg font-bold text-moss">
                  {simCompare.quantile_model_report.metrics.mae_p50_pax_per_min} pax/min
                </div>
              </div>
              <div className="rounded-2xl bg-well p-3">
                <div className="text-[11.5px] uppercase text-ink-muted">Crowd Level Accuracy</div>
                <div className="text-lg font-bold text-moss">
                  {simCompare.quantile_model_report.metrics.level_accuracy_pct}%
                </div>
              </div>
              <div className="rounded-2xl bg-well p-3">
                <div className="text-[11.5px] uppercase text-ink-muted">p10–p90 Coverage</div>
                <div className="text-lg font-bold text-ink">
                  {simCompare.quantile_model_report.metrics.interval_coverage_10_90_pct}%
                </div>
              </div>
              <div className="rounded-2xl bg-well p-3">
                <div className="text-[11.5px] uppercase text-ink-muted">Chrono Split Rows</div>
                <div className="text-lg font-bold text-sky-800">
                  {simCompare.quantile_model_report.metrics.train_rows.toLocaleString()} / {simCompare.quantile_model_report.metrics.test_rows.toLocaleString()}
                </div>
              </div>
            </div>
          )}

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <div>
              <h3 className="mb-2 text-[13px] font-bold uppercase text-ink-soft">Section 21 Worked Scenario (Cap=1,500)</h3>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-[12.5px] [&_td]:pr-3 [&_th]:pr-3">
                  <thead className="border-b border-line text-ink-muted">
                    <tr>
                      <th className="py-1.5">Strategy</th>
                      <th className="py-1.5">Train A</th>
                      <th className="py-1.5">Train B</th>
                      <th className="py-1.5">Train C</th>
                      <th className="py-1.5">Bus D</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line text-ink">
                    {simCompare.worked_scenario.cases.map((c) => (
                      <tr key={c.label}>
                        <td className="py-1.5 pr-2 font-semibold text-ink">{c.label}</td>
                        <td className="py-1.5">{c.train_a} ({c.train_a_pct}%)</td>
                        <td className="py-1.5">{c.train_b} ({c.train_b_pct}%)</td>
                        <td className="py-1.5">{c.train_c} ({c.train_c_pct}%)</td>
                        <td className="py-1.5">{c.bus_d_added}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            <div>
              <h3 className="mb-2 text-[13px] font-bold uppercase text-ink-soft">100-Seed Monte Carlo Comparison (Computer Trial)</h3>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-[12.5px] [&_td]:pr-3 [&_th]:pr-3">
                  <thead className="border-b border-line text-ink-muted">
                    <tr>
                      <th className="py-1.5">Follow %</th>
                      <th className="py-1.5">Naive Peak</th>
                      <th className="py-1.5">Balanced Peak</th>
                      <th className="py-1.5">Overcrowding Reduction</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line text-ink">
                    {simCompare.monte_carlo_100.results.map((r) => (
                      <tr key={r.follow_rate_pct}>
                        <td className="py-1.5 font-bold text-moss">{r.follow_rate_pct}%</td>
                        <td className="py-1.5 text-packed-ink">{r.naive_avg_peak_occ_pct}%</td>
                        <td className="py-1.5 text-moss">{r.balanced_avg_peak_occ_pct}%</td>
                        <td className="py-1.5 font-bold text-ink">{r.simulated_overcrowded_boarding_reduction_pct}%</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>

          {simCompare.adoption_and_damping && (
            <div className="grid grid-cols-1 gap-4 border-t border-line pt-3 lg:grid-cols-2">
              <div>
                <h3 className="mb-2 text-[13px] font-bold uppercase text-ink-soft">
                  Adoption Effect Experiment (5%, 20%, 60%, 70% · Computer Trial)
                </h3>
                <div className="grid grid-cols-4 gap-1.5 text-center text-[12.5px]">
                  {simCompare.adoption_and_damping.adoption_curve.map((a) => (
                    <div key={a.adoption_pct} className="rounded-xl bg-well p-2">
                      <div className="font-bold text-moss">{a.adoption_pct}% Adopt</div>
                      <div className="mt-0.5 text-ink font-bold">{a.peak_train_occ_pct}% peak</div>
                      <div className="text-[11.5px] text-ink-muted">A:{a.train_a_occ_pct}% B:{a.train_b_occ_pct}%</div>
                    </div>
                  ))}
                </div>
              </div>

              <div>
                <h3 className="mb-2 text-[13px] font-bold uppercase text-ink-soft">
                  With vs Without Damping Swing (α = 0.30 · Computer Trial)
                </h3>
                <div className="h-36 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={simCompare.adoption_and_damping.damping_comparison} margin={{ top: 4, right: 6, left: -24, bottom: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#DCDDD0" />
                      <XAxis dataKey="step" tick={{ fill: '#5F6057', fontSize: 10 }} />
                      <YAxis domain={[0, 100]} tick={{ fill: '#5F6057', fontSize: 10 }} />
                      <Tooltip contentStyle={{ backgroundColor: '#FAF9F5', border: '1px solid #DCDDD0', borderRadius: '10px', fontSize: '11px' }} />
                      <Bar dataKey="undamped_swing_pct" name="Undamped Swing %" fill="#F87171" radius={[3, 3, 0, 0]} />
                      <Bar dataKey="damped_swing_pct" name="Damped Swing %" fill="#34D399" radius={[3, 3, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Data Source Availability Matrix */}
      <div className="rounded-3xl border border-line bg-card p-5">
        <h2 className="mb-3 flex items-center gap-2 text-lg font-bold text-ink">
          <Database className="h-4 w-4 shrink-0 text-moss" />
          Live Data-Source Availability & Freshness Matrix
        </h2>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-[13px] [&_td]:pr-3 [&_th]:pr-3">
            <thead className="border-b border-line text-[11.5px] uppercase text-ink-muted">
              <tr>
                <th className="py-2">Source</th>
                <th className="py-2">Mode</th>
                <th className="py-2">Status</th>
                <th className="py-2">Rows</th>
                <th className="py-2">Last Fetch</th>
                <th className="py-2">Limitations</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line text-ink">
              {sources.map((s) => (
                <tr key={s.source_name}>
                  <td className="py-2.5 pr-3 font-semibold text-ink">{s.source_name}</td>
                  <td className="py-2.5 pr-3 text-ink-muted">{s.transport_mode}</td>
                  <td className="py-2.5 pr-3">
                    <span
                      className={`rounded-full px-2 py-0.5 text-[11.5px] font-bold ${
                        s.status === 'LIVE'
                          ? 'bg-mint text-moss'
                          : s.status === 'CACHED'
                            ? 'bg-sky-500/20 text-sky-800'
                            : s.status === 'HISTORICAL'
                              ? 'bg-ink/10 text-ink'
                              : 'bg-red-500/20 text-packed-ink'
                      }`}
                    >
                      {s.status}
                    </span>
                  </td>
                  <td className="py-2.5 pr-3">{s.record_count.toLocaleString()}</td>
                  <td className="py-2.5 pr-3 text-ink-muted">
                    {s.last_successful_fetch ? new Date(s.last_successful_fetch).toLocaleTimeString() : 'Never'}
                  </td>
                  <td className="py-2.5 text-[12.5px] text-ink-muted">{s.limitations}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Controlled Training Trigger & Runs Log */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="space-y-3 rounded-3xl border border-line bg-card p-5">
          <h2 className="flex items-center gap-2 text-lg font-bold text-ink">
            <ShieldCheck className="h-4 w-4 shrink-0 text-moss" />
            Trigger Real-Data Training & Label Audit
          </h2>
          <label className="block">
            <span className="block text-[11.5px] font-bold uppercase text-ink-muted">Admin API Key</span>
            <input
              type="password"
              value={adminKey}
              onChange={(e) => setAdminKey(e.target.value)}
              className="mt-1 w-full rounded-xl border border-line bg-well px-3 py-2 text-[13px] text-ink"
            />
          </label>
          <button
            type="button"
            disabled={retraining}
            onClick={() => void handleRetrain()}
            className="flex w-full items-center justify-center gap-2 rounded-2xl bg-sun px-4 py-2.5 text-[13px] font-bold text-ink hover:bg-sun-deep disabled:opacity-60"
          >
            <RefreshCw className={`h-4 w-4 ${retraining ? 'animate-spin' : ''}`} />
            {retraining ? 'Training LightGBM & XGBoost...' : 'Run Real-Data Model Training'}
          </button>
        </div>

        <div className="rounded-3xl border border-line bg-card p-5">
          <h2 className="mb-3 text-lg font-bold text-ink">Recent Training & Label Audit Runs</h2>
          <div className="max-h-56 space-y-2 overflow-y-auto">
            {runs.map((r) => (
              <div key={r.id} className="rounded-2xl border border-line bg-well p-3 text-[13px]">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-ink">{r.model_task}</span>
                  <span className="rounded-full bg-ink/8 px-2 py-0.5 text-[11.5px] font-bold text-moss">
                    {r.status}
                  </span>
                </div>
                <p className="mt-1 text-[12.5px] text-ink-soft">{r.message}</p>
              </div>
            ))}
          </div>
        </div>
      </div>
    </section>
  );
}
