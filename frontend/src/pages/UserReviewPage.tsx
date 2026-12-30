import { useEffect, useMemo, useState } from 'react';
import { CheckCircle2, MessageSquarePlus, ShieldAlert } from 'lucide-react';
import { CrowdBadge, modeLabel } from '../components/CrowdBadge';
import { api } from '../services/api';
import type {
  AccuracyAnswer,
  CrowdLevel,
  ReviewAccuracySummary,
  ReviewItem,
  RouteItem,
  SelectedJourneyContext,
  StopItem,
  TransportMode,
} from '../types/commutepulse';

interface UserReviewPageProps {
  routes: RouteItem[];
  journey?: SelectedJourneyContext;
}

const RATINGS: Array<{ id: CrowdLevel; quickLabel: string; badge: string; ring: string }> = [
  {
    id: 'low',
    quickLabel: 'Comfortable',
    badge: 'Seats available',
    ring: 'border-moss/40 bg-mint text-moss',
  },
  {
    id: 'moderate',
    quickLabel: 'Standing',
    badge: 'Standing room',
    ring: 'border-moderate/40 bg-[#fdf3d3] text-moderate-ink',
  },
  {
    id: 'high',
    quickLabel: 'Crowded',
    badge: 'Tight aisle',
    ring: 'border-orange-500/50 bg-orange-500/15 text-high-ink',
  },
  {
    id: 'very_high',
    quickLabel: 'Packed',
    badge: 'Hard to board',
    ring: 'border-red-500/50 bg-red-500/15 text-packed-ink',
  },
];

export function UserReviewPage({ routes, journey }: UserReviewPageProps) {
  const [mode, setMode] = useState<TransportMode>(journey?.selectedOption?.transport_mode ?? 'bus');
  const [modeRoutes, setModeRoutes] = useState<RouteItem[]>(() => routes.filter((r) => r.transport_mode === mode));
  const filteredRoutes = useMemo(
    () => (modeRoutes.length > 0 ? modeRoutes : routes.filter((r) => r.transport_mode === mode)),
    [modeRoutes, routes, mode],
  );
  const [routeUid, setRouteUid] = useState<string>(journey?.selectedOption?.route_uid ?? '');
  const [routeStops, setRouteStops] = useState<StopItem[]>([]);
  const [stopUid, setStopUid] = useState<string>('');

  const [observationTime, setObservationTime] = useState(() => {
    const d = new Date();
    return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
  });
  const [rating, setRating] = useState<CrowdLevel>('moderate');
  const [accuracyAnswer, setAccuracyAnswer] = useState<AccuracyAnswer>('as_predicted');
  const [coachNote, setCoachNote] = useState('');
  const [comment, setComment] = useState('');

  const [reviews, setReviews] = useState<ReviewItem[]>([]);
  const [accuracySummary, setAccuracySummary] = useState<ReviewAccuracySummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    api
      .getRoutes(mode, undefined, 150)
      .then((res) => {
        if (active && res.routes.length > 0) {
          setModeRoutes(res.routes);
        }
      })
      .catch(() => null);
    return () => {
      active = false;
    };
  }, [mode]);

  useEffect(() => {
    if (journey?.selectedOption) {
      setMode(journey.selectedOption.transport_mode);
      setRouteUid(journey.selectedOption.route_uid);
    }
  }, [journey?.selectedOption?.route_uid]);

  useEffect(() => {
    if (filteredRoutes.length > 0 && !filteredRoutes.some((r) => r.route_uid === routeUid)) {
      setRouteUid(filteredRoutes[0].route_uid);
    }
  }, [filteredRoutes, routeUid]);

  useEffect(() => {
    if (!routeUid) return;
    api
      .getStops({ route_uid: routeUid, mode, limit: 120 })
      .then((res) => {
        setRouteStops(res.stops);
        if (res.stops.length > 0) setStopUid(res.stops[0].stop_uid);
      })
      .catch(() => setRouteStops([]));
  }, [routeUid, mode]);

  useEffect(() => {
    setLoading(true);
    api
      .getReviews()
      .then((res) => {
        setReviews(res.reviews);
        setAccuracySummary(res.accuracy_summary ?? null);
      })
      .catch((err) => setError(err instanceof Error ? err.message : 'Unable to load reviews.'))
      .finally(() => setLoading(false));
  }, []);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccessMsg(null);
    if (!routeUid || !stopUid) {
      setError('Select a route and stop before submitting.');
      return;
    }
    setSubmitting(true);
    try {
      const created = await api.submitReview({
        transport_mode: mode,
        route_uid: routeUid,
        stop_uid: stopUid,
        observation_time: observationTime,
        crowd_rating: rating,
        accuracy_feedback: accuracyAnswer,
        coach_note: coachNote.trim() || undefined,
        comment: comment.trim() || undefined,
      });
      setReviews((prev) => [created, ...prev]);
      setCoachNote('');
      setComment('');
      const refreshed = await api.getReviews();
      setAccuracySummary(refreshed.accuracy_summary ?? null);
      setSuccessMsg('Thank you! Your ride report has been saved for fellow commuters.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Submission rejected.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <section className="space-y-4">
      <div>
        <p className="cp-eyebrow">Commuter Check-In</p>
        <h1 className="mt-1 text-3xl font-bold tracking-tight sm:text-4xl">Are you on this ride?</h1>
        <p className="mt-0.5 text-[13px] text-ink-muted">
          Share a quick 1-tap comfort report to help Chennai riders spot crowded trips early.
        </p>
      </div>

      <form onSubmit={handleSubmit} className="space-y-4 rounded-3xl border border-line bg-card p-5">
        <div>
          <span className="block text-[11.5px] font-bold uppercase tracking-wider text-ink-muted">Transport Mode</span>
          <div className="mt-1.5 flex flex-wrap gap-2">
            {(['bus', 'metro', 'suburban_train'] as const).map((m) => (
              <button
                key={m}
                type="button"
                onClick={() => setMode(m)}
                className={`rounded-full px-3.5 py-1.5 text-[13px] font-bold transition ${
                  mode === m ? 'bg-sun text-ink' : 'bg-well text-ink-soft hover:bg-ink/8'
                }`}
              >
                {modeLabel(m)}
              </button>
            ))}
          </div>
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <label className="block">
            <span className="block text-[11.5px] font-bold uppercase tracking-wider text-ink-muted">Route</span>
            <select
              aria-label="Review route"
              value={routeUid}
              onChange={(e) => setRouteUid(e.target.value)}
              className="mt-1 w-full rounded-xl border border-line bg-well px-3 py-2 text-[13px] font-semibold text-ink focus:outline-none"
            >
              {filteredRoutes.slice(0, 100).map((r) => (
                <option key={r.route_uid} value={r.route_uid}>
                  {r.short_name} — {r.long_name}
                </option>
              ))}
            </select>
          </label>

          <label className="block">
            <span className="block text-[11.5px] font-bold uppercase tracking-wider text-ink-muted">Stop / Station</span>
            <select
              aria-label="Review stop"
              value={stopUid}
              onChange={(e) => setStopUid(e.target.value)}
              className="mt-1 w-full rounded-xl border border-line bg-well px-3 py-2 text-[13px] font-semibold text-ink focus:outline-none"
            >
              {routeStops.map((s) => (
                <option key={s.stop_uid} value={s.stop_uid}>
                  {s.name}
                </option>
              ))}
            </select>
          </label>

          <label className="block">
            <span className="block text-[11.5px] font-bold uppercase tracking-wider text-ink-muted">Ride Time</span>
            <input
              type="time"
              aria-label="Observation time"
              value={observationTime}
              onChange={(e) => setObservationTime(e.target.value)}
              className="mt-1 w-full rounded-xl border border-line bg-well px-3 py-2 text-[13px] font-semibold text-ink focus:outline-none"
            />
          </label>
        </div>

        {/* Figma Quick Tap Comfort Buttons (Comfy / Standing / Crowded / Packed) */}
        <div>
          <span className="block text-[11.5px] font-bold uppercase tracking-wider text-ink-muted">
            How crowded is it? (Quick Tap)
          </span>
          <div className="mt-1.5 grid grid-cols-2 gap-2.5 sm:grid-cols-4">
            {RATINGS.map((r) => (
              <button
                key={r.id}
                type="button"
                onClick={() => setRating(r.id)}
                className={`rounded-2xl border p-3 text-left transition ${
                  rating === r.id
                    ? `${r.ring} ring-2 ring-sun`
                    : 'border-line bg-well text-ink-soft hover:border-line'
                }`}
              >
                <div className="text-sm font-bold">{r.quickLabel}</div>
                <div className="mt-0.5 text-[12.5px] opacity-85">{r.badge}</div>
              </button>
            ))}
          </div>
        </div>

        <div>
          <span className="block text-[11.5px] font-bold uppercase tracking-wider text-ink-muted">
            Did it match the app&apos;s prediction?
          </span>
          <div className="mt-1.5 grid grid-cols-3 gap-2">
            {(
              [
                { id: 'lower', label: 'Calmer' },
                { id: 'as_predicted', label: 'As predicted' },
                { id: 'higher', label: 'More crowded' },
              ] as const
            ).map((opt) => (
              <button
                key={opt.id}
                type="button"
                onClick={() => setAccuracyAnswer(opt.id)}
                className={`rounded-xl border px-3 py-2 text-[13px] font-bold transition ${
                  accuracyAnswer === opt.id
                    ? 'border-ink bg-sage text-moss'
                    : 'border-line bg-well text-ink-soft hover:border-line'
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <label className="block">
            <span className="block text-[11.5px] font-bold uppercase tracking-wider text-ink-muted">
              Coach / Zone (optional)
            </span>
            <input
              type="text"
              maxLength={48}
              value={coachNote}
              onChange={(e) => setCoachNote(e.target.value)}
              placeholder="e.g., Rear seats free, Coach C3 busy"
              className="mt-1 w-full rounded-xl border border-line bg-well px-3 py-2 text-[13px] text-ink placeholder:text-ink-muted"
            />
          </label>
          <label className="block">
            <span className="block text-[11.5px] font-bold uppercase tracking-wider text-ink-muted">
              Short Note (optional)
            </span>
            <input
              type="text"
              maxLength={280}
              value={comment}
              onChange={(e) => setComment(e.target.value)}
              placeholder="e.g., Delayed near Guindy; next bus right behind."
              className="mt-1 w-full rounded-xl border border-line bg-well px-3 py-2 text-[13px] text-ink placeholder:text-ink-muted focus:border-moss/40 focus:outline-none"
            />
          </label>
        </div>

        {error && (
          <div className="flex items-center gap-2 rounded-xl border border-red-500/30 bg-red-50 p-3 text-[13px] text-packed-ink">
            <ShieldAlert className="h-4 w-4 shrink-0" /> {error}
          </div>
        )}
        {successMsg && (
          <div className="flex items-center gap-2 rounded-xl border border-moss/40 bg-mint p-3 text-[13px] text-moss">
            <CheckCircle2 className="h-4 w-4 shrink-0" /> {successMsg}
          </div>
        )}

        <button
          type="submit"
          disabled={submitting}
          className="flex w-full items-center justify-center gap-2 rounded-2xl bg-sun px-5 py-3 text-sm font-bold text-ink hover:bg-sun-deep disabled:opacity-60"
        >
          <MessageSquarePlus className="h-4 w-4" />
          {submitting ? 'Submitting...' : 'Submit Ride Check-In'}
        </button>
      </form>

      <div className="rounded-3xl border border-line bg-card p-5">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-lg font-bold text-ink">Recent Community Check-Ins</h2>
          {accuracySummary && accuracySummary.accuracy_pct !== null && (
            <span className="rounded-full border border-moss/40 bg-sage px-3 py-0.5 text-[12.5px] font-bold text-moss">
              Prediction match: {accuracySummary.accuracy_pct}% ({accuracySummary.as_predicted_count}/{accuracySummary.total_rated})
            </span>
          )}
        </div>
        {loading ? (
          <p className="text-[13px] text-ink-muted">Loading community feedback...</p>
        ) : reviews.length === 0 ? (
          <p className="text-[13px] text-ink-muted">No commuter check-ins recorded yet. Be the first to report your ride!</p>
        ) : (
          <div className="space-y-2.5">
            {reviews.map((rev) => (
              <div key={rev.id} className="rounded-2xl border border-line bg-well p-3.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <span className="text-[13px] font-bold text-ink">
                      {rev.stop_name} · {rev.route_short_name}
                    </span>
                    <span className="ml-2 text-[12.5px] text-ink-muted">
                      {modeLabel(rev.transport_mode)} · {rev.observation_time}
                    </span>
                  </div>
                  <div className="flex items-center gap-1.5">
                    {rev.accuracy_feedback && (
                      <span className="rounded-full border border-line bg-ink/8 px-2 py-0.5 text-[11.5px] font-bold uppercase text-ink-soft">
                        {rev.accuracy_feedback.replace('_', ' ')}
                      </span>
                    )}
                    <CrowdBadge level={rev.crowd_rating} compact />
                  </div>
                </div>
                {rev.coach_note && <p className="mt-1 text-[12.5px] font-semibold text-moss">Zone: {rev.coach_note}</p>}
                {rev.comment && <p className="mt-1 text-[13px] text-ink-soft">{rev.comment}</p>}
                <div className="mt-1 text-[11.5px] text-ink-muted">
                  Community report · {new Date(rev.created_at).toLocaleString()}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}
