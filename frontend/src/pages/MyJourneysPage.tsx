import { useEffect, useState } from 'react';
import { ArrowRight, Bookmark, Compass, Home, Map as MapIcon, Star, Trash2, TrainFront } from 'lucide-react';
import { api } from '../services/api';
import { useHomeWork } from '../services/places';
import { modeLabel } from '../components/CrowdBadge';
import type {
  CommuterProfile,
  PlannerMode,
  RouteItem,
  SavedJourneyItem,
  SelectedJourneyContext,
  TransportMode,
} from '../types/commutepulse';
import { UserReviewPage } from './UserReviewPage';

interface MyJourneysPageProps {
  profile: CommuterProfile;
  routes: RouteItem[];
  journey: SelectedJourneyContext;
  onSelectSavedJourney: (origin: string, destination: string, mode: PlannerMode, departureTime: string, routeUid?: string | null) => void;
  onOpenCrowdMap: () => void;
  onOpenCoachXRay: (routeUid?: string | null) => void;
}

export function MyJourneysPage({
  profile,
  routes,
  journey,
  onSelectSavedJourney,
  onOpenCrowdMap,
  onOpenCoachXRay,
}: MyJourneysPageProps) {
  const [savedList, setSavedList] = useState<SavedJourneyItem[]>([]);
  const [loading, setLoading] = useState(true);
  const homeWork = useHomeWork(profile);
  const hasJourney = Boolean(journey.origin && journey.destination);
  const [savingCurrent, setSavingCurrent] = useState(false);

  const loadJourneys = () => {
    setLoading(true);
    api
      .getSavedJourneys(profile.user_uid)
      .then((res) => setSavedList(res.journeys))
      .catch(() => setSavedList([]))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadJourneys();
  }, [profile.user_uid]);

  const handleSaveCurrentFavourite = async () => {
    setSavingCurrent(true);
    try {
      await api.saveJourney(profile.user_uid, {
        origin: journey.origin,
        destination: journey.destination,
        transport_mode: journey.travelMode,
        departure_time: journey.departureTime,
        route_uid: journey.selectedOption?.route_uid,
        route_code: journey.selectedOption?.route_code,
        is_favourite: true,
      });
      loadJourneys();
    } finally {
      setSavingCurrent(false);
    }
  };

  const handleDelete = async (id: number) => {
    await api.deleteSavedJourney(profile.user_uid, id).catch(() => null);
    setSavedList((prev) => prev.filter((x) => x.id !== id));
  };

  return (
    <section className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="cp-eyebrow">Saved Commutes &amp; Ride Check-In</p>
          <h1 className="mt-1 text-3xl font-bold tracking-tight sm:text-4xl">My Commute</h1>
        </div>
        {hasJourney && (
          <button
            type="button"
            disabled={savingCurrent}
            onClick={() => void handleSaveCurrentFavourite()}
            className="inline-flex items-center gap-1.5 rounded-full bg-sun px-3.5 py-1.5 text-[13px] font-bold text-ink hover:bg-sun-deep"
          >
            <Star className="h-3.5 w-3.5 fill-ink" />
            {savingCurrent ? 'Saving...' : `Bookmark ${journey.origin} → ${journey.destination}`}
          </button>
        )}
      </div>

      {/* Saved Home <-> Work Quick Card */}
      {homeWork && (
        <div className="rounded-3xl border border-moss/40 bg-card p-4">
          <div className="mb-2 flex items-center gap-1.5 text-[12.5px] font-bold uppercase tracking-wider text-moss">
            <Home className="h-3.5 w-3.5" /> Daily Home &amp; Work Shortcut
          </div>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            <button
              type="button"
              onClick={() => onSelectSavedJourney(homeWork.home, homeWork.work, 'all', profile.morning_time)}
              className="flex items-center justify-between rounded-2xl border border-line bg-well px-4 py-3 text-left hover:border-moss/40"
            >
              <div>
                <div className="text-[13px] font-bold text-ink">
                  {homeWork.home} → {homeWork.work}
                </div>
                <div className="text-[12.5px] text-ink-muted">Morning commute · {profile.morning_time}</div>
              </div>
              <ArrowRight className="h-4 w-4 text-moss" />
            </button>

            <button
              type="button"
              onClick={() => onSelectSavedJourney(homeWork.work, homeWork.home, 'all', profile.evening_time)}
              className="flex items-center justify-between rounded-2xl border border-line bg-well px-4 py-3 text-left hover:border-moss/40"
            >
              <div>
                <div className="text-[13px] font-bold text-ink">
                  {homeWork.work} → {homeWork.home}
                </div>
                <div className="text-[12.5px] text-ink-muted">Evening return · {profile.evening_time}</div>
              </div>
              <ArrowRight className="h-4 w-4 text-moss" />
            </button>
          </div>
        </div>
      )}

      {/* Saved & Recent Corridors */}
      <div className="rounded-3xl border border-line bg-card p-5">
        <h2 className="mb-3 flex items-center gap-2 text-lg font-bold text-ink">
          <Bookmark className="h-4 w-4 text-moss" /> Saved &amp; Recent Routes
        </h2>
        {loading ? (
          <p className="text-[13px] text-ink-muted">Loading your saved journeys...</p>
        ) : savedList.length === 0 ? (
          <div className="rounded-2xl bg-well p-4 text-center text-[13px] text-ink-muted">
            No saved journeys yet. Plan a route on Explore and it will appear here.
          </div>
        ) : (
          <div className="space-y-2.5">
            {savedList.map((item) => (
              <div
                key={item.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-line bg-well p-3.5"
              >
                <div>
                  <div className="flex items-center gap-2 text-sm font-bold text-ink">
                    {item.is_favourite && <Star className="h-3.5 w-3.5 fill-sun text-moss" />}
                    <span>{item.origin}</span>
                    <ArrowRight className="h-3.5 w-3.5 text-moss" />
                    <span>{item.destination}</span>
                  </div>
                  <div className="mt-0.5 text-[12.5px] text-ink-muted">
                    {item.route_code ? `Service ${item.route_code} · ` : ''}
                    {item.transport_mode === 'all'
                      ? 'Any mode'
                      : item.transport_mode.includes('bus_')
                        ? item.transport_mode.replace('_', ' + ')
                        : modeLabel(item.transport_mode as TransportMode)}{' '}
                    · {item.departure_time}
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() =>
                      onSelectSavedJourney(
                        item.origin,
                        item.destination,
                        item.transport_mode as PlannerMode,
                        item.departure_time,
                        item.route_uid,
                      )
                    }
                    className="inline-flex items-center gap-1 rounded-xl bg-sun px-2.5 py-1.5 text-[12.5px] font-bold text-ink"
                  >
                    <Compass className="h-3 w-3" /> Plan
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      onSelectSavedJourney(
                        item.origin,
                        item.destination,
                        item.transport_mode as PlannerMode,
                        item.departure_time,
                        item.route_uid,
                      );
                      onOpenCrowdMap();
                    }}
                    className="inline-flex items-center gap-1 rounded-xl border border-line bg-card px-2.5 py-1.5 text-[12.5px] font-semibold text-ink"
                  >
                    <MapIcon className="h-3 w-3 text-moss" /> Map
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      onSelectSavedJourney(
                        item.origin,
                        item.destination,
                        item.transport_mode as PlannerMode,
                        item.departure_time,
                        item.route_uid,
                      );
                      onOpenCoachXRay(item.route_uid);
                    }}
                    className="inline-flex items-center gap-1 rounded-xl border border-line bg-card px-2.5 py-1.5 text-[12.5px] font-semibold text-ink"
                  >
                    <TrainFront className="h-3 w-3 text-moss" /> Coach X-Ray
                  </button>
                  <button
                    type="button"
                    aria-label="Remove saved journey"
                    onClick={() => void handleDelete(item.id)}
                    className="rounded-xl p-1.5 text-ink-muted hover:bg-red-500/15 hover:text-packed-ink"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Simple 1-Tap Check-In Feedback Section */}
      <UserReviewPage routes={routes} journey={journey} />
    </section>
  );
}
