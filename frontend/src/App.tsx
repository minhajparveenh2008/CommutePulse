import { useCallback, useEffect, useState } from 'react';
import { ArrowLeft } from 'lucide-react';
import { BackButton } from './components/BackButton';
import { BrandMark, SideMenu } from './components/SideMenu';
import { TopBar } from './components/TopBar';
import { WelcomeAuthScreen } from './components/WelcomeAuthScreen';
import { AlertsPage } from './pages/AlertsPage';
import { CoachXRayPage } from './pages/CoachXRayPage';
import { CrowdMapPage } from './pages/CrowdMapPage';
import { ModelLabPage } from './pages/ModelLabPage';
import { MyJourneysPage } from './pages/MyJourneysPage';
import { ProfilePage } from './pages/ProfilePage';
import { RecommendationPage } from './pages/RecommendationPage';
import { EtmPage } from './pages/EtmPage';
import { api } from './services/api';
import { forgetEmail } from './services/emailAddress';
import type {
  CommuterProfile,
  RouteItem,
  ScenarioName,
  ScenarioState,
  ScreenTab,
  SelectedJourneyContext,
} from './types/commutepulse';

const PROFILE_STORAGE_KEY = 'commutepulse_user_uid';

/** Planner defaults from the profile: their usual time, and their way to travel when they use only one. */
function plannerDefaults(profile: CommuterProfile): Pick<SelectedJourneyContext, 'departureTime' | 'travelMode'> {
  const [first, ...others] = profile.preferred_modes;
  return { departureTime: profile.morning_time, travelMode: first && others.length === 0 ? first : 'all' };
}

export function App() {
  const [profile, setProfile] = useState<CommuterProfile | null>(null);
  const [authChecked, setAuthChecked] = useState(false);

  const [activeTab, setActiveTab] = useState<ScreenTab>('home');
  const [, setTabHistory] = useState<ScreenTab[]>([]);
  const [menuOpen, setMenuOpen] = useState(false);
  const [routes, setRoutes] = useState<RouteItem[]>([]);
  const [scenario, setScenario] = useState<ScenarioState>({
    scenario: 'normal',
    is_simulated: false,
    load_guard_max_occupancy_pct: 65,
    label: 'Normal Live Conditions',
  });
  const [simLoading, setSimLoading] = useState(false);
  const [apiOnline, setApiOnline] = useState(true);
  const [coachRouteUid, setCoachRouteUid] = useState<string | undefined>(undefined);
  const [unreadAlertsCount, setUnreadAlertsCount] = useState(0);
  const [mapShowWeatherLayer, setMapShowWeatherLayer] = useState(false);
  const [mapJourneyFocus, setMapJourneyFocus] = useState(false);

  const [selectedJourney, setSelectedJourney] = useState<SelectedJourneyContext>({
    // Blank until the commuter plans a trip, so the planner shows its placeholders.
    origin: '',
    destination: '',
    travelMode: 'all',
    departureTime: '08:30',
    arrivalBy: false,
    horizonMinutes: 15,
    selectedVehicleId: null,
    selectedOption: null,
    availableOptions: [],
  });

  useEffect(() => {
    const storedUid = typeof window !== 'undefined' ? window.localStorage.getItem(PROFILE_STORAGE_KEY) : null;

    // Settled one by one, so a single failing endpoint never signs the commuter out on refresh.
    Promise.allSettled([
      api.health(),
      api.getRoutes('all', undefined, 500),
      api.getAlerts(),
      storedUid ? api.getProfile(storedUid) : Promise.resolve(null),
    ])
      .then(([health, routeRes, alertRes, savedProfile]) => {
        setApiOnline(health.status === 'fulfilled' && health.value.status === 'ok');
        if (health.status === 'fulfilled') {
          setScenario(health.value.scenario);
        }
        if (routeRes.status === 'fulfilled') setRoutes(routeRes.value.routes);
        if (alertRes.status === 'fulfilled') setUnreadAlertsCount(alertRes.value.alerts.filter((a) => !a.is_read).length);
        if (savedProfile.status === 'fulfilled' && savedProfile.value) {
          const saved = savedProfile.value;
          setProfile(saved);
          setSelectedJourney((prev) => ({ ...prev, ...plannerDefaults(saved) }));
        }
      })
      .finally(() => setAuthChecked(true));
  }, []);

  // Keep checking the service, so a restart does not leave "Service offline" on screen.
  useEffect(() => {
    const timer = window.setInterval(() => {
      api
        .health()
        .then((health) => {
          setApiOnline(health.status === 'ok');
        })
        .catch(() => setApiOnline(false));
    }, 30_000);
    return () => window.clearInterval(timer);
  }, []);

  const closeMenu = useCallback(() => setMenuOpen(false), []);

  const navigateToTab = useCallback((tab: ScreenTab) => {
    if (tab === 'map') setMapJourneyFocus(false);
    setActiveTab((current) => {
      if (current !== tab) setTabHistory((history) => [...history.slice(-9), current]);
      return tab;
    });
  }, []);

  const goBack = useCallback(() => {
    setTabHistory((history) => {
      const previous = history[history.length - 1];
      if (previous) {
        setActiveTab(previous);
        return history.slice(0, -1);
      }
      navigateToTab('home');
      return history;
    });
  }, []);

  // Each screen starts at the top instead of inheriting the last scroll position.
  useEffect(() => {
    document.documentElement.scrollTop = 0;
  }, [activeTab]);

  const handleSignedIn = (signedProfile: CommuterProfile) => {
    setProfile(signedProfile);
    if (typeof window !== 'undefined') {
      window.localStorage.setItem(PROFILE_STORAGE_KEY, signedProfile.user_uid);
    }
    setSelectedJourney((prev) => ({ ...prev, ...plannerDefaults(signedProfile) }));
    navigateToTab('home');
  };

  const handleSignOut = () => {
    if (typeof window !== 'undefined') {
      window.localStorage.removeItem(PROFILE_STORAGE_KEY);
      window.localStorage.removeItem('commutepulse_access_token');
      forgetEmail();
    }
    setProfile(null);
    setActiveTab('home');
  };

  const handleLanguageChange = async (language: 'en' | 'ta' | 'te' | 'hi') => {
    if (!profile) return;
    try {
      const updated = await api.updateProfile(profile.user_uid, { preferred_language: language });
      setProfile(updated);
    } catch {
      // The immediate local language switch remains usable even if profile saving is delayed.
    }
  };

  const handleSelectScenario = async (next: ScenarioName) => {
    setSimLoading(true);
    try {
      const updated = await api.setScenario(next);
      setScenario(updated);
    } catch {
      // keep previous scenario
    } finally {
      setSimLoading(false);
    }
  };

  if (!authChecked) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-canvas text-ink-soft">
        <div className="text-center">
          <div className="mb-3 flex justify-center">
            <BrandMark />
          </div>
          <p className="text-[13px] font-semibold text-ink-muted">Loading CommutePulse Chennai...</p>
        </div>
      </div>
    );
  }

  if (!profile) {
    return <WelcomeAuthScreen onSignedIn={handleSignedIn} />;
  }

  return (
    <div className="min-h-screen bg-canvas text-ink">
      <TopBar
        menuOpen={menuOpen}
        onOpenMenu={() => setMenuOpen(true)}
        hasUnreadAlerts={unreadAlertsCount > 0}
        profile={profile}
        onSelectTab={navigateToTab}
        scenario={scenario}
        onSelectScenario={handleSelectScenario}
        simLoading={simLoading}
        onLanguageChange={handleLanguageChange}
      />

      {!apiOnline && (
        <div className="mx-auto mt-4 max-w-[1180px] px-4 sm:px-9">
          <div className="rounded-2xl border border-red-500/40 bg-red-50 px-4 py-2.5 text-[13px] text-packed-ink">
            Live Chennai transit backend unreachable. Start FastAPI server to restore live MTC, weather &amp; route feeds.
          </div>
        </div>
      )}

      <main className="mx-auto max-w-[1180px] px-4 pt-5 sm:px-9 sm:pt-9">
        {activeTab !== 'home' && (
          <div className="mb-4">
            <BackButton onClick={goBack} />
          </div>
        )}
        {activeTab === 'home' && (
          <RecommendationPage
            profile={profile}
            scenario={scenario}
            journey={selectedJourney}
            onJourneyChange={setSelectedJourney}
            onNavigateToMap={(focusWeather = false) => {
              setMapShowWeatherLayer(focusWeather);
              navigateToTab('map');
              setMapJourneyFocus(!focusWeather);
            }}
            onNavigateToCoach={(uid, opt) => {
              setCoachRouteUid(uid);
              if (opt) {
                setSelectedJourney((prev) => ({ ...prev, selectedOption: opt, selectedVehicleId: null }));
              }
              navigateToTab('coach');
            }}
          />
        )}

        {activeTab === 'map' && (
          <CrowdMapPage
            scenario={scenario}
            journey={selectedJourney}
            focusSelectedVehicle={mapJourneyFocus}
            defaultShowWeather={mapShowWeatherLayer}
            onInspectCoach={(routeUid, vehicleUid, mode) => {
              setCoachRouteUid(routeUid || undefined);
              setSelectedJourney((prev) => ({
                ...prev,
                travelMode: mode ?? prev.travelMode,
                selectedVehicleId: vehicleUid ?? null,
                selectedOption:
                  routeUid && prev.selectedOption?.route_uid !== routeUid
                    ? null
                    : prev.selectedOption,
              }));
              navigateToTab('coach');
            }}
            onPlanFromStop={(stopName) => {
              setSelectedJourney((prev) => ({ ...prev, origin: stopName, selectedVehicleId: null }));
              navigateToTab('home');
            }}
          />
        )}

        {activeTab === 'coach' && (
          <CoachXRayPage
            scenario={scenario}
            journey={selectedJourney}
            initialRouteUid={coachRouteUid}
          />
        )}

        {activeTab === 'etm' && profile.role === 'conductor' && <EtmPage />}

        {activeTab === 'journeys' && (
          <MyJourneysPage
            profile={profile}
            routes={routes}
            journey={selectedJourney}
            onSelectSavedJourney={(origin, destination, mode, departureTime, routeUid) => {
              setSelectedJourney((prev) => ({
                ...prev,
                origin,
                destination,
                travelMode: mode,
                departureTime,
                selectedVehicleId: null,
              }));
              setCoachRouteUid(routeUid || undefined);
              navigateToTab('home');
            }}
            onOpenCrowdMap={() => navigateToTab('map')}
            onOpenCoachXRay={(routeUid) => {
              if (routeUid) setCoachRouteUid(routeUid);
              navigateToTab('coach');
            }}
          />
        )}

        {activeTab === 'alerts' && (
          <AlertsPage
            scenario={scenario}
            journey={selectedJourney}
            onAlertsUpdated={setUnreadAlertsCount}
          />
        )}

        {activeTab === 'profile' && (
          <ProfilePage
            profile={profile}
            onProfileUpdated={(updated) => {
              setProfile(updated);
            }}
            onSignOut={handleSignOut}
            onOpenDiagnostics={() => navigateToTab('model_lab')}
          />
        )}

        {activeTab === 'model_lab' && (
          <div className="space-y-4">
            <button
              type="button"
              onClick={() => navigateToTab('profile')}
              className="inline-flex items-center gap-1.5 rounded-full border border-line bg-card px-3.5 py-1.5 text-[13px] font-bold text-ink hover:border-moss/40"
            >
              <ArrowLeft className="h-3.5 w-3.5 text-moss" />
              Back to Profile
            </button>
            <ModelLabPage />
          </div>
        )}
        <footer className="mt-10 flex flex-wrap justify-between gap-2 border-t border-line py-6 text-[13px] text-ink-muted">
          <span>Good commutes make better days.</span>
          <span>CommutePulse · Chennai moves with you.</span>
        </footer>
      </main>

      <SideMenu
        open={menuOpen}
        activeTab={activeTab}
        unreadAlertsCount={unreadAlertsCount}
        isConductor={profile.role === 'conductor'}
        onSelectTab={navigateToTab}
        onClose={closeMenu}
      />
    </div>
  );
}

export default App;
