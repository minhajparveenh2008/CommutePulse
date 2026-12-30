import { useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  ArrowLeftRight,
  ArrowRight,
  Bookmark,
  Compass,
  Crosshair,
  Home,
  Map as MapIcon,
  Star,
  TrainFront,
} from 'lucide-react';
import { CrowdBadge, modeLabel, serviceName } from '../components/CrowdBadge';
import { CrowdReliefPanel } from '../components/CrowdReliefPanel';
import { EmailDeliveryNote } from '../components/EmailDeliveryNote';
import { EmailOptIn } from '../components/EmailOptIn';
import { VehicleIcon, VehicleRow } from '../components/VehicleIcon';
import { HUB_LIST } from '../config/hubs';
import { api } from '../services/api';
import { getAppLanguage, localizePlace, speakText, t } from '../i18n';
import { isEmail, rememberEmailChoice, rememberedEmailChoice, type EmailChoice } from '../services/emailAddress';
import { useHomeWork } from '../services/places';
import type {
  CommuterProfile,
  EmailDelivery,
  HorizonMinutes,
  PlannerMode,
  RecommendationCandidate,
  RecommendationResponse,
  RoutePreference,
  SavedJourneyItem,
  ScenarioState,
  SelectedJourneyContext,
  StopItem,
  TransportMode,
  WeatherLiveResponse,
} from '../types/commutepulse';

interface RecommendationPageProps {
  profile: CommuterProfile;
  scenario: ScenarioState;
  journey: SelectedJourneyContext;
  onJourneyChange: (next: SelectedJourneyContext) => void;
  onNavigateToMap: (focusWeather?: boolean) => void;
  onNavigateToCoach: (routeUid: string, option?: RecommendationCandidate) => void;
}

const PLANNER_MODES: Array<{ id: PlannerMode; label: string }> = [
  { id: 'all', label: 'All' },
  { id: 'bus', label: 'Bus' },
  { id: 'suburban_train', label: 'Electric Train' },
  { id: 'metro', label: 'Metro' },
  { id: 'bus_metro', label: 'Bus + Metro' },
  { id: 'bus_suburban', label: 'Bus + Suburban' },
];

function timeGreeting(): string {
  const hr = new Date().getHours();
  if (hr < 12) return 'Good morning';
  if (hr < 17) return 'Good afternoon';
  return 'Good evening';
}

/** Vehicle icons shown on each planner chip. */
const CHIP_ICONS: Record<PlannerMode, TransportMode[]> = {
  all: [],
  bus: ['bus'],
  suburban_train: ['suburban_train'],
  metro: ['metro'],
  bus_metro: ['bus', 'metro'],
  bus_suburban: ['bus', 'suburban_train'],
};

export function RecommendationPage({
  profile,
  scenario,
  journey,
  onJourneyChange,
  onNavigateToMap,
  onNavigateToCoach,
}: RecommendationPageProps) {
  const todayIso = new Date().toISOString().slice(0, 10);
  const [origin, setOrigin] = useState(journey.origin);
  const [destination, setDestination] = useState(journey.destination);
  const homeWork = useHomeWork(profile);
  const [mode, setMode] = useState<PlannerMode>(journey.travelMode || 'all');
  const [preference, setPreference] = useState<RoutePreference>('least_crowded');
  const [travelDate, setTravelDate] = useState(journey.travelDate || todayIso);
  const [departureTime, setDepartureTime] = useState(journey.departureTime || profile.morning_time || '08:30');
  const [arrivalBy, setArrivalBy] = useState(Boolean(journey.arrivalBy));
  const [horizon, setHorizon] = useState<HorizonMinutes>(journey.horizonMinutes ?? 15);

  const [originSuggestions, setOriginSuggestions] = useState<StopItem[]>([]);
  const [destSuggestions, setDestSuggestions] = useState<StopItem[]>([]);
  const [showOriginAC, setShowOriginAC] = useState(false);
  const [showDestAC, setShowDestAC] = useState(false);
  const [locating, setLocating] = useState(false);
  const [locationMsg, setLocationMsg] = useState<string | null>(null);

  const [savedJourneys, setSavedJourneys] = useState<SavedJourneyItem[]>([]);
  const [result, setResult] = useState<RecommendationResponse | null>(null);
  const [weather, setWeather] = useState<WeatherLiveResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [emailAlert, setEmailAlert] = useState<EmailChoice>(rememberedEmailChoice);
  const [sendingEmail, setSendingEmail] = useState(false);
  const [emailDelivery, setEmailDelivery] = useState<EmailDelivery | null>(null);
  const [emailError, setEmailError] = useState<string | null>(null);
  const recommendationAbortRef = useRef<AbortController | null>(null);


  useEffect(() => {
    if (journey.origin) setOrigin(journey.origin);
    if (journey.destination) setDestination(journey.destination);
    if (journey.travelMode) setMode(journey.travelMode);
    if (journey.departureTime) setDepartureTime(journey.departureTime);
  }, [journey.origin, journey.destination, journey.travelMode, journey.departureTime]);

  useEffect(() => {
    const voice = (event: Event) => {
      const transcript = String((event as CustomEvent).detail || '').trim();
      if (!transcript) return;
      setDestination(transcript);
    };
    window.addEventListener('commutepulse-voice', voice);
    return () => window.removeEventListener('commutepulse-voice', voice);
  }, []);

  useEffect(() => {
    const q = origin.trim();
    if (q.length < 2) {
      setOriginSuggestions([]);
      return;
    }
    const t = window.setTimeout(() => {
      api.getStops({ q, limit: 6 }).then((r) => setOriginSuggestions(r.stops)).catch(() => setOriginSuggestions([]));
    }, 180);
    return () => window.clearTimeout(t);
  }, [origin]);

  useEffect(() => {
    const q = destination.trim();
    if (q.length < 2) {
      setDestSuggestions([]);
      return;
    }
    const t = window.setTimeout(() => {
      api.getStops({ q, limit: 6 }).then((r) => setDestSuggestions(r.stops)).catch(() => setDestSuggestions([]));
    }, 180);
    return () => window.clearTimeout(t);
  }, [destination]);

  const loadSaved = () => {
    api.getSavedJourneys(profile.user_uid).then((r) => setSavedJourneys(r.journeys)).catch(() => setSavedJourneys([]));
  };

  const runRecommendation = async (
    o = origin,
    d = destination,
    m = mode,
    dep = departureTime,
    tDate = travelDate,
    arrBy = arrivalBy,
    saveToHistory = false,
  ): Promise<boolean> => {
    const cleanO = o.trim();
    const cleanD = d.trim();
    if (!cleanO || !cleanD) {
      setError('Enter where you are starting from and where you are going.');
      return false;
    }
    if (cleanO.toLowerCase() === cleanD.toLowerCase()) {
      setError('Please choose two different Chennai locations.');
      return false;
    }
    setLoading(true);
    setError(null);
    setEmailDelivery(null);
    setEmailError(null);
    recommendationAbortRef.current?.abort();
    const abortController = new AbortController();
    recommendationAbortRef.current = abortController;
    try {
      const data = await api.getRecommendations({
        origin: cleanO,
        destination: cleanD,
        transport_mode: m,
        preference,
        departure_time: dep,
        travel_date: tDate,
        arrival_by: arrBy,
        horizon_minutes: horizon,
        need_space: profile.accessibility_pref === 'seat_priority',
        user_id: profile.user_uid,
      }, abortController.signal);
      setResult(data);
      // Alternatives are only offered when the usual service is crowded.
      const calmer = data.crowd_relief?.calmer_options.map((item) => item.option) ?? [];
      const allOpts = data.primary_decision ? [data.primary_decision, ...calmer] : [];
      onJourneyChange({
        origin: data.origin,
        destination: data.destination,
        travelMode: m,
        departureTime: dep,
        travelDate: tDate,
        arrivalBy: arrBy,
        horizonMinutes: horizon,
        selectedVehicleId: null,
        selectedOption: data.primary_decision,
        availableOptions: allOpts,
      });
      if (saveToHistory) {
        api
          .saveJourney(profile.user_uid, {
            origin: data.origin,
            destination: data.destination,
            transport_mode: m,
            departure_time: dep,
            route_uid: data.primary_decision?.route_uid,
            route_code: data.primary_decision?.route_code,
            is_favourite: false,
          })
          .then(loadSaved)
          .catch(() => null);
      }
      return data.primary_decision !== null;
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return false;
      setError(err instanceof Error ? err.message : 'Unable to check routes right now.');
      return false;
    } finally {
      setLoading(false);
    }
  };

  /** Plans the trip and, when "Send email alert" is ticked, emails the same forecast. */
  const handlePlanJourney = async () => {
    if (emailAlert.enabled && !isEmail(emailAlert.email)) {
      setError('Enter a valid email ID for your email alert, or untick the box.');
      return;
    }
    rememberEmailChoice(emailAlert);
    const planning = runRecommendation(origin, destination, mode, departureTime, travelDate, arrivalBy, true);
    if (!emailAlert.enabled || !origin.trim() || !destination.trim()) return;
    setSendingEmail(true);
    try {
      // Sent at the same moment as the search, not after it.
      const delivery = await api.sendTripEmail({
        email: emailAlert.email.trim(),
        origin: origin.trim(),
        destination: destination.trim(),
        transport_mode: mode,
        departure_time: departureTime,
        travel_date: travelDate,
        arrival_by: arrivalBy,
      });
      setEmailDelivery(delivery);
    } catch (err) {
      // When the trip itself could not be planned, that message is enough.
      if (await planning) setEmailError(err instanceof Error ? err.message : 'The email could not be sent.');
    } finally {
      setSendingEmail(false);
    }
  };

  useEffect(() => {
    if (origin.trim() && destination.trim()) {
      void runRecommendation(origin, destination, mode, departureTime, travelDate, arrivalBy, false);
    }
    loadSaved();
    api
      .getWeather(false)
      .then(setWeather)
      .catch(() => null);
  }, [scenario.scenario]);

  const handleUseCurrentLocation = () => {
    if (!navigator.geolocation) {
      setLocationMsg('Location services are unavailable in this browser.');
      return;
    }
    setLocating(true);
    setLocationMsg(null);
    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        try {
          const stRes = await api.getStops({ limit: 350 });
          let best: StopItem | null = null;
          let bestDist = Infinity;
          for (const st of stRes.stops) {
            const d =
              Math.hypot(st.latitude - pos.coords.latitude, st.longitude - pos.coords.longitude);
            if (d < bestDist) {
              bestDist = d;
              best = st;
            }
          }
          if (best) {
            setOrigin(best.name);
            setLocationMsg(`Nearest Chennai stop detected: ${best.name}`);
          } else {
            setLocationMsg('Could not find a nearby Chennai transit stop.');
          }
        } catch {
          setLocationMsg('Could not match current location to Chennai stops.');
        } finally {
          setLocating(false);
        }
      },
      () => {
        setLocationMsg('Location permission declined. Enter your starting stop manually.');
        setLocating(false);
      },
      { timeout: 6000 },
    );
  };

  const handleSaveFavourite = async () => {
    if (!origin.trim() || !destination.trim()) {
      setError('Enter both stops before saving a favourite.');
      return;
    }
    const activeOpt = journey.selectedOption ?? result?.primary_decision;
    await api
      .saveJourney(profile.user_uid, {
        origin: origin.trim(),
        destination: destination.trim(),
        transport_mode: mode,
        departure_time: departureTime,
        route_uid: activeOpt?.route_uid,
        route_code: activeOpt?.route_code,
        is_favourite: true,
      })
      .then(loadSaved)
      .catch(() => null);
  };

  const activeChoice = journey.selectedOption ?? result?.primary_decision ?? null;
  const language = getAppLanguage(profile.preferred_language);
  const firstName = profile.full_name.split(' ')[0];
  const favourites = savedJourneys.filter((j) => j.is_favourite);
  const recents = savedJourneys.filter((j) => !j.is_favourite).slice(0, 3);
  const isFavourited = favourites.some(
    (f) => f.origin.toLowerCase() === origin.trim().toLowerCase() && f.destination.toLowerCase() === destination.trim().toLowerCase(),
  );

  const relief = result?.crowd_relief ?? null;

  return (
    <section className="space-y-6">
      {/* 1. Greeting + weather */}
      <div className="flex items-end justify-between gap-4">
        <div className="min-w-0">
          <p className="cp-eyebrow">Your city. Your next move.</p>
          <h1 className="mt-1.5 text-2xl font-bold tracking-tight sm:mt-2 sm:text-4xl">
            {timeGreeting()}, {firstName}.
          </h1>
        </div>
        {weather && (
          <div className="shrink-0 rounded-2xl border border-line bg-card px-3 py-2 text-lg font-bold" aria-label={`Today's temperature ${Math.round(weather.current.temperature_c)} degrees Celsius`}>
            {/rain|drizzle|thunder/i.test(weather.current.condition) ? '🌧️' : '☀️'} {Math.round(weather.current.temperature_c)}°C
          </div>
        )}
      </div>

      {/* 2. Hero */}
      <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between md:gap-6 overflow-hidden rounded-3xl border-b-[6px] border-ink bg-sun px-5 py-5 sm:border-b-8 sm:px-8 sm:py-6">
        <div>
          <p className="text-[11px] font-bold uppercase tracking-[0.06em] sm:text-[12px] sm:tracking-[0.14em]">The city moves. You move smarter.</p>
          <p className="mt-3 text-3xl font-bold leading-[1.22] tracking-tight sm:text-4xl sm:leading-[1.22]">
            Your ride.
            <br />
            Minus the rush.
          </p>
          <p className="mt-3 text-[15px] md:max-w-[220px] leading-5 text-ink-soft">Bus, local or metro. Find your room to breathe.</p>
        </div>
        <VehicleRow className="shrink-0 md:pr-4" />
      </div>

      {/* 3. Load balancing note (from the routing engine) */}
      {result?.anti_herding_note && (
        <button
          type="button"
          onClick={() => onNavigateToMap(false)}
          className="flex w-full items-center gap-4 rounded-3xl border border-line bg-sage px-5 py-4 text-left transition hover:border-moss/50"
        >
          <span className="hidden shrink-0 items-center gap-1.5 sm:flex">
            <VehicleIcon mode="suburban_train" className="h-6" />
            <ArrowRight className="h-3.5 w-3.5" />
            <VehicleIcon mode="bus" className="h-6" />
          </span>
          <span className="flex-1">
            <span className="cp-eyebrow block">Smart load balancing</span>
            <span className="mt-0.5 block text-[15px]">{result.anti_herding_note}</span>
          </span>
          <ArrowRight className="h-4.5 w-4.5 shrink-0" />
        </button>
      )}

      {/* 4. Mode chips */}
      <div className="grid grid-cols-3 gap-2 sm:flex sm:flex-wrap" role="group" aria-label="Transport mode">
        {PLANNER_MODES.map((m) => (
          <button
            key={m.id}
            type="button"
            aria-pressed={mode === m.id}
            onClick={() => {
              setMode(m.id);
              if (origin.trim() && destination.trim()) {
                void runRecommendation(origin, destination, m.id, departureTime, travelDate, arrivalBy, false);
              }
            }}
            className={`flex min-h-[68px] flex-col items-center justify-center gap-1.5 rounded-2xl border px-0.5 text-[12px] font-semibold sm:min-h-11 sm:flex-row sm:gap-2.5 sm:px-3.5 sm:text-sm transition ${
              mode === m.id ? 'border-ink bg-sun' : 'border-line bg-card text-ink-soft hover:border-ink-muted'
            }`}
          >
            {CHIP_ICONS[m.id].length > 0 && (
              <span className="flex h-6 items-center gap-2 sm:gap-2.5">
                {CHIP_ICONS[m.id].map((icon) => (
                  <VehicleIcon key={icon} mode={icon} className={icon === 'bus' ? 'h-5' : 'h-6'} />
                ))}
              </span>
            )}
            {m.label}
          </button>
        ))}
      </div>

      {/* 5. Journey planner */}
      <div className="cp-card">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-xl font-bold">Where to?</h2>
          <button
            type="button"
            onClick={() => void handleSaveFavourite()}
            className="inline-flex items-center gap-1.5 rounded-xl border border-line px-3 py-1.5 text-[13px] font-semibold hover:border-ink-muted"
          >
            <Star className={`h-3.5 w-3.5 ${isFavourited ? 'fill-sun' : ''}`} />
            {isFavourited ? 'Route Saved' : 'Save Favourite'}
          </button>
        </div>
        <div className="space-y-3">
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-[1fr_auto_1fr] sm:items-center">
            <div className="relative rounded-2xl border border-line bg-well px-3.5 py-2.5">
              <div className="flex items-center justify-between">
                <span className="text-[11.5px] font-bold uppercase tracking-wider text-ink-soft">From</span>
                <button
                  type="button"
                  disabled={locating}
                  onClick={handleUseCurrentLocation}
                  className="cp-tap inline-flex items-center gap-1 text-[12px] font-bold text-ink-soft hover:underline"
                >
                  <Crosshair className="h-3 w-3" />
                  {locating ? 'Locating...' : 'Near me'}
                </button>
              </div>
              <input
                aria-label="Starting location"
                value={origin}
                onFocus={() => setShowOriginAC(true)}
                onBlur={() => window.setTimeout(() => setShowOriginAC(false), 150)}
                onChange={(e) => {
                  setOrigin(e.target.value);
                  setShowOriginAC(true);
                }}
                placeholder="Starting stop, e.g. Tambaram"
                className="mt-0.5 w-full bg-transparent text-sm font-bold text-ink placeholder:text-sm placeholder:text-ink-soft focus:outline-none"
              />
              {showOriginAC && (originSuggestions.length > 0 || origin.trim().length < 2) && (
                <div className="absolute left-0 right-0 top-full z-30 mt-1 max-h-48 overflow-y-auto rounded-2xl border border-line bg-card p-1.5 text-ink shadow-lg">
                  {(originSuggestions.length > 0
                    ? originSuggestions.map((s) => ({ name: s.name, tag: modeLabel(s.transport_mode) }))
                    : HUB_LIST.map((h) => ({ name: h, tag: 'Hub' }))
                  ).map((item, idx) => (
                    <button
                      key={`${item.name}-${idx}`}
                      type="button"
                      onMouseDown={() => {
                        setOrigin(item.name);
                        setShowOriginAC(false);
                      }}
                      className="flex w-full items-center justify-between rounded-xl px-3 py-1.5 text-left text-[13px] hover:bg-ink/8"
                    >
                      <span className="font-semibold">{item.name}</span>
                      <span className="text-[11.5px] text-moss">{item.tag}</span>
                    </button>
                  ))}
                </div>
              )}
            </div>

            <button
              type="button"
              aria-label="Swap origin and destination"
              onClick={() => {
                setOrigin(destination);
                setDestination(origin);
              }}
              className="mx-auto flex h-9 w-9 items-center justify-center rounded-full bg-night text-sun transition hover:scale-105"
            >
              <ArrowLeftRight className="h-4 w-4 rotate-90 sm:rotate-0" />
            </button>

            <div className="relative rounded-2xl border border-line bg-well px-3.5 py-2.5">
              <span className="block text-[11.5px] font-bold uppercase tracking-wider text-ink-soft">To</span>
              <input
                aria-label="Destination"
                value={destination}
                onFocus={() => setShowDestAC(true)}
                onBlur={() => window.setTimeout(() => setShowDestAC(false), 150)}
                onChange={(e) => {
                  setDestination(e.target.value);
                  setShowDestAC(true);
                }}
                placeholder="Destination, e.g. Guindy"
                className="mt-0.5 w-full bg-transparent text-sm font-bold text-ink placeholder:text-sm placeholder:text-ink-soft focus:outline-none"
              />
              {showDestAC && (destSuggestions.length > 0 || destination.trim().length < 2) && (
                <div className="absolute left-0 right-0 top-full z-30 mt-1 max-h-48 overflow-y-auto rounded-2xl border border-line bg-card p-1.5 text-ink shadow-lg">
                  {(destSuggestions.length > 0
                    ? destSuggestions.map((s) => ({ name: s.name, tag: modeLabel(s.transport_mode) }))
                    : HUB_LIST.map((h) => ({ name: h, tag: 'Hub' }))
                  ).map((item, idx) => (
                    <button
                      key={`${item.name}-${idx}`}
                      type="button"
                      onMouseDown={() => {
                        setDestination(item.name);
                        setShowDestAC(false);
                      }}
                      className="flex w-full items-center justify-between rounded-xl px-3 py-1.5 text-left text-[13px] hover:bg-ink/8"
                    >
                      <span className="font-semibold">{item.name}</span>
                      <span className="text-[11.5px] text-moss">{item.tag}</span>
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>

          {locationMsg && (
            <p className="text-[12.5px] font-semibold text-ink-soft">{locationMsg}</p>
          )}

          <div className="grid grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)] gap-2 sm:grid-cols-4">
            <label className="block rounded-2xl border border-line bg-well px-3 py-2 max-[350px]:col-span-2">
              <span className="block text-[11.5px] font-bold uppercase tracking-wider text-ink-soft">Date</span>
              <input
                type="date"
                aria-label="Travel date"
                value={travelDate}
                onChange={(e) => setTravelDate(e.target.value)}
                className="mt-0.5 w-full bg-transparent text-[13px] font-bold text-ink focus:outline-none"
              />
            </label>

            <div className="rounded-2xl border border-line bg-well px-3 py-2 max-[350px]:col-span-2">
              <div className="flex items-center justify-between text-[11.5px] font-bold uppercase text-ink-soft">
                <button
                  type="button"
                  onClick={() => setArrivalBy((v) => !v)}
                  className="cp-tap uppercase underline decoration-ink-muted"
                >
                  {arrivalBy ? 'Arrive by' : 'Depart at'}
                </button>
              </div>
              <input
                type="time"
                aria-label="Departure time"
                value={departureTime}
                onChange={(e) => setDepartureTime(e.target.value)}
                className="mt-0.5 w-full bg-transparent text-[13px] font-bold text-ink focus:outline-none"
              />
            </div>

            <label className="col-span-2 block rounded-2xl border border-line bg-well px-3 py-2 sm:col-span-1">
              <span className="block text-[11.5px] font-bold uppercase tracking-wider text-ink-soft">Priority</span>
              <select
                aria-label="Route preference"
                value={preference}
                onChange={(e) => setPreference(e.target.value as RoutePreference)}
                className="mt-0.5 w-full bg-transparent text-[13px] font-bold text-ink focus:outline-none"
              >
                <option value="least_crowded" className="bg-card text-ink">Least Crowded</option>
                <option value="balanced" className="bg-card text-ink">Balanced</option>
                <option value="fastest" className="bg-card text-ink">Fastest</option>
              </select>
            </label>

            <label className="col-span-2 block rounded-2xl border border-line bg-well px-3 py-2 sm:col-span-1">
              <span className="block text-[11.5px] font-bold uppercase tracking-wider text-ink-soft">When</span>
              <select
                aria-label="Forecast horizon"
                value={horizon}
                onChange={(e) => setHorizon(Number(e.target.value) as HorizonMinutes)}
                className="mt-0.5 w-full bg-transparent text-[13px] font-bold text-ink focus:outline-none"
              >
                <option value={0} className="bg-card text-ink">Now</option>
                <option value={15} className="bg-card text-ink">+15 min</option>
                <option value={30} className="bg-card text-ink">+30 min</option>
                <option value={60} className="bg-card text-ink">+60 min</option>
                <option value={120} className="bg-card text-ink">+120 min</option>
              </select>
            </label>
          </div>

          {/* Home / Work, Favourites, and Recents */}
          <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
            {homeWork && (
              <button
                type="button"
                onClick={() => {
                  setOrigin(homeWork.home);
                  setDestination(homeWork.work);
                  void runRecommendation(homeWork.home, homeWork.work, mode, departureTime, travelDate, arrivalBy, true);
                }}
                className="inline-flex items-center gap-1 rounded-full bg-well px-2.5 py-1.5 text-[12.5px] font-bold text-ink sm:py-1"
              >
                <Home className="h-3 w-3" /> {homeWork.home} → {homeWork.work}
              </button>
            )}
            {favourites.slice(0, 3).map((fav) => (
              <button
                key={`fav-${fav.id}`}
                type="button"
                onClick={() => {
                  setOrigin(fav.origin);
                  setDestination(fav.destination);
                  void runRecommendation(fav.origin, fav.destination, fav.transport_mode as PlannerMode, departureTime, travelDate, arrivalBy, false);
                }}
                className="rounded-full bg-well px-2.5 py-1.5 text-[12.5px] font-bold text-ink sm:py-1"
              >
                ★ {fav.origin} → {fav.destination}
              </button>
            ))}
            {Array.from(
              new Map(
                recents.map((rec) => [
                  `${rec.origin.toLowerCase()}->${rec.destination.toLowerCase()}`,
                  rec,
                ]),
              ).values(),
            ).map((rec) => (
              <button
                key={`rec-${rec.id}`}
                type="button"
                onClick={() => {
                  setOrigin(rec.origin);
                  setDestination(rec.destination);
                  void runRecommendation(rec.origin, rec.destination, rec.transport_mode as PlannerMode, departureTime, travelDate, arrivalBy, false);
                }}
                className="inline-flex items-center gap-1 rounded-full bg-well px-2.5 py-1.5 text-[12.5px] font-semibold text-ink sm:py-1"
              >
                <Bookmark className="h-2.5 w-2.5" /> {rec.origin} → {rec.destination}
              </button>
            ))}
          </div>

          <EmailOptIn choice={emailAlert} onChange={setEmailAlert} />

          {error && (
            <div className="rounded-xl bg-red-50 px-3 py-2 text-[13px] font-medium text-packed-ink">{error}</div>
          )}

          <button
            type="button"
            disabled={loading || sendingEmail}
            onClick={() => void handlePlanJourney()}
            className="flex w-full items-center justify-center gap-2 rounded-2xl bg-night px-5 py-3.5 text-[15px] font-bold text-sun transition hover:bg-black disabled:opacity-60"
          >
            <Compass className="h-4 w-4" />
            {loading ? 'Finding Best Commute...' : sendingEmail ? 'Sending your email...' : 'Plan My Journey'}
          </button>
          {emailError && (
            <p role="alert" className="rounded-xl bg-red-50 px-3 py-2 text-[13px] text-packed-ink">{emailError}</p>
          )}
          {emailDelivery && <EmailDeliveryNote delivery={emailDelivery} />}
        </div>
      </div>

      {/* 4. Clear, Actionable Recommendations */}
      {loading && !result ? (
        <div className="animate-pulse space-y-3 rounded-3xl border border-line bg-card p-5">
          <div className="h-5 w-44 rounded bg-ink/8" />
          <div className="h-24 rounded-2xl bg-ink/8" />
        </div>
      ) : result && (result.route_available === false || !activeChoice) ? (
        <div className="rounded-3xl border border-orange-400/35 bg-card p-5 text-center">
          <AlertTriangle className="mx-auto h-6 w-6 text-high-ink" />
          <h2 className="mt-2 text-base font-bold text-ink">No direct or connected service matched</h2>
          <p className="mt-1 text-[13px] text-ink-soft">{result.honest_status_message}</p>
        </div>
      ) : (
        result &&
        activeChoice && (
          <div className="space-y-8">
            {/* Your smart decision */}
            <div className="overflow-hidden rounded-3xl bg-night text-white">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-night-line px-5 py-4">
                <h2 className="text-[13px] font-bold uppercase tracking-[0.12em] text-sun">{t(language, 'recommended')}</h2>
              </div>
              <div className="space-y-4 p-5 sm:p-6">
                {result.time_note && <p className="rounded-xl bg-night-soft px-4 py-3 text-sm text-mint">{result.time_note}</p>}

                {relief && (
                  <CrowdReliefPanel
                    relief={relief}
                    selected={activeChoice}
                    onPickTime={(time) => {
                      setDepartureTime(time);
                      setArrivalBy(false);
                      void runRecommendation(origin, destination, mode, time, travelDate, false, false);
                    }}
                    onPickOption={(option) => onJourneyChange({ ...journey, selectedOption: option })}
                  />
                )}

                <div>
                  <div className="rounded-2xl border border-night-line bg-night-soft p-4 sm:p-5">
                    <p className="text-[12px] font-bold uppercase tracking-wide text-white/80">{activeChoice.route_code === result.primary_decision?.route_code ? t(language, 'recommended') : 'Choice'}</p>
                    <h3 className="mt-3 text-lg font-bold">
                      {activeChoice.transport_mode === 'suburban_train'
                        ? `Train ${activeChoice.route_code}`
                        : activeChoice.transport_mode === 'metro'
                          ? `Metro ${activeChoice.route_code}`
                          : `Bus ${activeChoice.route_code}`}
                    </h3>
                    <p className="mt-1 text-sm text-white/75">{serviceName(activeChoice)}</p>
                    <div className="mt-4">
                      <CrowdBadge level={activeChoice.crowd_level} occupancyPct={activeChoice.estimated_occupancy_pct} />
                    </div>
                  </div>
                </div>

                <dl className="grid grid-cols-2 gap-x-4 gap-y-3 border-t border-night-line pt-4 text-sm">
                  <div>
                    <dt className="text-[12.5px] text-white/65">{t(language, 'from')}</dt>
                    <dd className="font-semibold">{localizePlace(activeChoice.origin_stop_name, language)}</dd>
                  </div>
                  <div>
                    <dt className="text-[12.5px] text-white/65">{t(language, 'to')}</dt>
                    <dd className="font-semibold">{localizePlace(activeChoice.destination_stop_name || result.destination, language)}</dd>
                  </div>
                  <div>
                    <dt className="text-[12.5px] text-white/65">Departure</dt>
                    <dd className="font-semibold">{activeChoice.suggested_departure}</dd>
                  </div>
                  <div>
                    <dt className="text-[12.5px] text-white/65">Travel duration</dt>
                    <dd className="font-semibold">{activeChoice.estimated_travel_min} min</dd>
                  </div>
                </dl>

                {activeChoice.legs && activeChoice.legs.length > 1 && (
                  <div className="space-y-2 rounded-2xl border border-night-line p-3">
                    {activeChoice.legs.map((leg, index) => (
                      <div key={`${leg.route_uid}-${index}`} className="grid grid-cols-2 gap-2 text-sm">
                        <div>
                          <p className="text-[12px] text-white/65">Leg {index + 1}</p>
                          <p className="font-semibold">
                            {leg.transport_mode === 'suburban_train' ? 'Train' : leg.transport_mode === 'metro' ? 'Metro' : 'Bus'} {leg.route_code}
                          </p>
                        </div>
                        <div className="text-right">
                          <p className="font-semibold">{leg.depart} → {leg.arrive}</p>
                          <p className="text-[12px] text-white/65">{localizePlace(leg.board_at, language)} → {localizePlace(leg.get_down_at, language)}</p>
                        </div>
                      </div>
                    ))}
                  </div>
                )}

                <div className="flex flex-wrap gap-2">
                  {activeChoice && (
                    <button
                      type="button"
                      onClick={() => {
                        const from = localizePlace(activeChoice.origin_stop_name, language);
                        const to = localizePlace(activeChoice.destination_stop_name || result.destination, language);
                        const transport = activeChoice.transport_mode === 'suburban_train'
                          ? 'suburban train'
                          : activeChoice.transport_mode === 'metro'
                            ? 'metro'
                            : 'bus';
                        const announcement = language === 'en'
                          ? `Your journey is from ${from} to ${to}. The recommended transport is ${transport}. The exact service is ${activeChoice.route_code}. The suggested departure time is ${activeChoice.suggested_departure}. The expected journey duration is ${activeChoice.estimated_travel_min} minutes. The predicted crowd level is ${activeChoice.crowd_level}.`
                          : language === 'ta'
                            ? `உங்கள் பயணம் ${from} முதல் ${to} வரை. பரிந்துரைக்கப்படும் போக்குவரத்து ${transport}. சேவை எண் ${activeChoice.route_code}. புறப்படும் நேரம் ${activeChoice.suggested_departure}. பயண நேரம் ${activeChoice.estimated_travel_min} நிமிடங்கள். எதிர்பார்க்கப்படும் கூட்ட நிலை ${activeChoice.crowd_level}.`
                            : language === 'te'
                              ? `మీ ప్రయాణం ${from} నుండి ${to} వరకు. సిఫార్సు చేసిన రవాణా ${transport}. సేవా సంఖ్య ${activeChoice.route_code}. బయలుదేరే సమయం ${activeChoice.suggested_departure}. ప్రయాణ వ్యవధి ${activeChoice.estimated_travel_min} నిమిషాలు. అంచనా రద్దీ స్థాయి ${activeChoice.crowd_level}.`
                              : `आपकी यात्रा ${from} से ${to} तक है। अनुशंसित परिवहन ${transport} है। सेवा संख्या ${activeChoice.route_code} है। प्रस्थान समय ${activeChoice.suggested_departure} है। यात्रा अवधि ${activeChoice.estimated_travel_min} मिनट है। अनुमानित भीड़ स्तर ${activeChoice.crowd_level} है।`;
                        speakText(announcement, language);
                      }}
                      className="inline-flex h-11 items-center justify-center rounded-2xl border border-night-line px-4 text-sm font-bold"
                    >
                      🔊
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => onNavigateToMap(false)}
                    className="inline-flex flex-1 items-center justify-center gap-2 whitespace-nowrap rounded-2xl bg-sun px-4 py-3 text-sm font-bold text-ink hover:bg-sun-deep"
                  >
                    <MapIcon className="h-4 w-4" /> {t(language, 'viewMap')}
                  </button>
                  <button
                    type="button"
                    onClick={() => onNavigateToCoach(activeChoice.route_uid, activeChoice)}
                    className="inline-flex flex-1 items-center justify-center gap-2 whitespace-nowrap rounded-2xl border border-night-line px-4 py-3 text-sm font-bold hover:border-sun/60"
                  >
                    <TrainFront className="h-4 w-4 text-sun" /> {t(language, 'viewCoach')}
                  </button>
                </div>
              </div>
            </div>

          </div>
        )
      )}

    </section>
  );
}
