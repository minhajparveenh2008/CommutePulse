import { useState } from 'react';
import { Bell, CloudRain, MapPin, Menu, Mic, Radio, ShieldAlert, SlidersHorizontal, Timer, Trophy, Volume2, VolumeX } from 'lucide-react';
import type { CommuterProfile, ScenarioName, ScenarioState, ScreenTab } from '../types/commutepulse';
import { getAppLanguage, isSpeechMuted, localizePlace, setAppLanguage, setSpeechMuted, speakText, speechLocale } from '../i18n';

interface TopBarProps {
  menuOpen: boolean;
  onOpenMenu: () => void;
  hasUnreadAlerts: boolean;
  profile: CommuterProfile;
  onSelectTab: (tab: ScreenTab) => void;
  scenario: ScenarioState;
  onSelectScenario: (s: ScenarioName) => void;
  simLoading: boolean;
  onLanguageChange: (language: 'en' | 'ta' | 'te' | 'hi') => void;
}

const SCENARIOS: Array<{ id: ScenarioName; label: string; icon: typeof Radio }> = [
  { id: 'normal', label: 'Normal', icon: Radio },
  { id: 'heavy_rain', label: 'Rain', icon: CloudRain },
  { id: 'chepauk_cricket', label: 'Chepauk', icon: Trophy },
  { id: 'service_delay', label: 'Delay', icon: Timer },
];

const ICON_BUTTON =
  'h-11 items-center justify-center gap-2 rounded-2xl border border-night-line text-[13px] font-semibold text-white transition hover:border-sun/60';

export function TopBar({
  menuOpen,
  onOpenMenu,
  hasUnreadAlerts,
  profile,
  onSelectTab,
  scenario,
  onSelectScenario,
  simLoading,
  onLanguageChange,
}: TopBarProps) {
  const [showConditions, setShowConditions] = useState(false);
  const [language, setLanguage] = useState(getAppLanguage(profile.preferred_language));
  const [muted, setMuted] = useState(() => isSpeechMuted());

  const startVoiceInput = () => {
    const SpeechRecognition = (window as typeof window & {
      SpeechRecognition?: new () => { lang: string; start: () => void; onresult: (event: { results: ArrayLike<{ 0: { transcript: string } }> }) => void };
      webkitSpeechRecognition?: new () => { lang: string; start: () => void; onresult: (event: { results: ArrayLike<{ 0: { transcript: string } }> }) => void };
    }).SpeechRecognition || (window as typeof window & {
      webkitSpeechRecognition?: new () => { lang: string; start: () => void; onresult: (event: { results: ArrayLike<{ 0: { transcript: string } }> }) => void };
    }).webkitSpeechRecognition;
    if (!SpeechRecognition) return;
    const recognition = new SpeechRecognition();
    recognition.lang = speechLocale(language);
    recognition.onresult = (event) => {
      const transcript = event.results[0]?.[0]?.transcript;
      if (transcript) window.dispatchEvent(new CustomEvent('commutepulse-voice', { detail: transcript }));
    };
    recognition.start();
  };

  return (
    <header className="sticky top-0 z-[1090] bg-night pt-[env(safe-area-inset-top)] text-white">
      <div className="mx-auto flex min-h-16 max-w-[1180px] items-center justify-between gap-3 px-4 py-2.5 sm:min-h-[72px] sm:py-3 sm:px-9">
        <div className="flex min-w-0 items-center gap-3">
          <button
            type="button"
            aria-label="Open menu"
            aria-haspopup="dialog"
            aria-expanded={menuOpen}
            onClick={onOpenMenu}
            className="relative flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-sun text-ink transition hover:bg-sun-deep"
          >
            <Menu className="h-5 w-5" />
            {hasUnreadAlerts && <span aria-hidden="true" className="absolute -right-1 -top-1 h-3 w-3 rounded-full border-2 border-night bg-packed" />}
          </button>
          <button
            type="button"
            onClick={() => onSelectTab('home')}
            className="hidden text-xl font-bold tracking-tight md:block"
          >
            Commute<span className="text-sun">Pulse</span>
          </button>
          <div className="min-w-0 md:ml-3 md:border-l md:border-night-line md:pl-5">
            <div className="flex items-center gap-2 text-sm font-semibold sm:text-base">
              <MapPin className="h-4 w-4 shrink-0 text-sun" />
              <span className="whitespace-nowrap">{localizePlace('Chennai', language)}<span className="hidden sm:inline">, {localizePlace('Tamil Nadu', language)}</span></span>
            </div>
          </div>
        </div>

        <div className="flex shrink-0 items-center gap-2">
          <select
            aria-label="Language"
            value={language}
            onChange={(event) => {
              const next = event.target.value as 'en' | 'ta' | 'te' | 'hi';
              setLanguage(next);
              setAppLanguage(next);
              onLanguageChange(next);
            }}
            className="h-11 rounded-2xl border border-night-line bg-night px-2 text-[12px] font-bold text-white"
          >
            <option value="en">EN</option>
            <option value="ta">த</option>
            <option value="te">తె</option>
            <option value="hi">हि</option>
          </select>
          <button
            type="button"
            aria-label="Voice input"
            onClick={startVoiceInput}
            className={`${ICON_BUTTON} hidden w-11 sm:inline-flex`}
          >
            <Mic className="h-4 w-4 text-sun" />
          </button>
          <button
            type="button"
            aria-label={muted ? 'Unmute sound' : 'Mute sound'}
            aria-pressed={muted}
            title={muted ? 'Unmute' : 'Mute'}
            onClick={() => {
              const nextMuted = !muted;
              setMuted(nextMuted);
              setSpeechMuted(nextMuted);
              if (!nextMuted) {
                speakText(document.querySelector('main')?.innerText.slice(0, 1200) || 'CommutePulse', language);
              }
            }}
            className={`${ICON_BUTTON} hidden w-11 sm:inline-flex ${muted ? 'border-night-line/60 opacity-75' : ''}`}
          >
            {muted ? <VolumeX className="h-4 w-4 text-white/60" /> : <Volume2 className="h-4 w-4 text-sun" />}
          </button>
          <button
            type="button"
            aria-expanded={showConditions}
            aria-label="Travel conditions"
            onClick={() => setShowConditions((v) => !v)}
            className={`${ICON_BUTTON} inline-flex px-3 ${showConditions || scenario.is_simulated ? 'border-sun/60 bg-sun/10' : ''}`}
          >
            <SlidersHorizontal className="h-4 w-4 text-sun" />
            <span className="hidden sm:inline">{SCENARIOS.find((s) => s.id === scenario.scenario)?.label ?? 'Normal'}</span>
          </button>
          <button type="button" aria-label="Open notifications" onClick={() => onSelectTab('alerts')} className={`${ICON_BUTTON} hidden w-11 sm:inline-flex`}>
            <Bell className="h-4 w-4 text-sun" />
          </button>
          <button
            type="button"
            aria-label="Open account"
            onClick={() => onSelectTab('profile')}
            className="flex h-11 w-11 items-center justify-center rounded-2xl bg-sun text-base font-bold text-ink"
          >
            {profile.full_name.slice(0, 1).toUpperCase()}
          </button>
        </div>
      </div>

      {showConditions && (
        <div className="border-t border-night-line px-4 py-3 sm:px-9">
          <div className="mx-auto flex max-w-[1108px] flex-wrap items-center justify-between gap-2">
            <span className="text-[13px] text-white/75">
              Try a travel condition scenario (does not alter stored live observations):
            </span>
            <div className="flex flex-wrap gap-1.5">
              {SCENARIOS.map((sc) => {
                const Icon = sc.icon;
                const active = scenario.scenario === sc.id;
                return (
                  <button
                    key={sc.id}
                    type="button"
                    disabled={simLoading}
                    onClick={() => {
                      onSelectScenario(sc.id);
                      setShowConditions(false);
                    }}
                    className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-[13px] font-semibold transition ${
                      active ? 'border-sun bg-sun text-ink' : 'border-night-line text-white hover:border-sun/60'
                    }`}
                  >
                    <Icon className="h-3.5 w-3.5" />
                    {sc.label}
                  </button>
                );
              })}
            </div>
          </div>
        </div>
      )}

      {scenario.is_simulated && (
        <div className="bg-sun px-4 py-1.5 text-center text-[13px] font-semibold text-ink">
          <ShieldAlert className="mr-1.5 inline h-4 w-4" />
          {scenario.label}. Live feeds remain intact.
        </div>
      )}
    </header>
  );
}
