import { useEffect, useState } from 'react';
import { Check, Cpu, LogOut, ShieldCheck, Trash2, User } from 'lucide-react';
import { api } from '../services/api';
import { setAppLanguage, t } from '../i18n';
import { findUnknownArea } from '../services/places';
import type { AlertPreferences, CommuterProfile, TransportMode } from '../types/commutepulse';

interface ProfilePageProps {
  profile: CommuterProfile;
  onProfileUpdated: (p: CommuterProfile) => void;
  onSignOut: () => void;
  onOpenDiagnostics: () => void;
}

export function ProfilePage({
  profile,
  onProfileUpdated,
  onSignOut,
  onOpenDiagnostics,
}: ProfilePageProps) {
  const [fullName, setFullName] = useState(profile.full_name);
  const [homeArea, setHomeArea] = useState(profile.home_area || '');
  const [workArea, setWorkArea] = useState(profile.work_area || '');
  const [morningTime, setMorningTime] = useState(profile.morning_time);
  const [eveningTime, setEveningTime] = useState(profile.evening_time);
  const [language, setLanguage] = useState<'en' | 'ta' | 'te' | 'hi'>(profile.preferred_language);
  const [modes, setModes] = useState<TransportMode[]>(profile.preferred_modes);
  const [accessPref, setAccessPref] = useState<'standard' | 'seat_priority'>(
    // Only a seat or extra space changes the plan; walking distance is not in the data.
    profile.accessibility_pref === 'seat_priority' ? 'seat_priority' : 'standard',
  );

  const [saving, setSaving] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [alertPrefs, setAlertPrefs] = useState<AlertPreferences | null>(null);
  const [whatsappNumber, setWhatsappNumber] = useState('');
  const [whatsappOtp, setWhatsappOtp] = useState('');
  const [whatsappConsent, setWhatsappConsent] = useState(false);
  const [whatsappStatus, setWhatsappStatus] = useState('');

  useEffect(() => {
    api.getAlerts().then((res) => setAlertPrefs(res.preferences)).catch(() => setAlertPrefs(null));
  }, []);

  const toggleMode = (m: TransportMode) => {
    setModes((prev) =>
      prev.includes(m) ? (prev.length > 1 ? prev.filter((x) => x !== m) : prev) : [...prev, m],
    );
  };

  const startWhatsAppVerification = async () => {
    setWhatsappStatus('');
    try {
      const result = await api.startWhatsAppVerification(whatsappNumber.trim(), whatsappConsent);
      setWhatsappStatus(result.detail);
    } catch (err) {
      setWhatsappStatus(err instanceof Error ? err.message : 'Could not start WhatsApp verification.');
    }
  };

  const verifyWhatsApp = async () => {
    setWhatsappStatus('');
    try {
      const result = await api.verifyWhatsAppNumber(whatsappNumber.trim(), whatsappOtp.trim());
      setWhatsappStatus(`WhatsApp number verified: ${result.phone_masked}`);
      setAlertPrefs(await api.updateWhatsAppPreference(false));
    } catch (err) {
      setWhatsappStatus(err instanceof Error ? err.message : 'Could not verify WhatsApp number.');
    }
  };

  const toggleWhatsApp = async () => {
    if (!alertPrefs) return;
    try {
      setAlertPrefs(await api.updateWhatsAppPreference(!alertPrefs.whatsapp_opt_in));
    } catch (err) {
      setWhatsappStatus(err instanceof Error ? err.message : 'Could not update WhatsApp preference.');
    }
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    setSavedMsg(null);
    try {
      const areaError = await findUnknownArea(homeArea, workArea);
      if (areaError) {
        setError(areaError);
        return;
      }
      const updated = await api.updateProfile(profile.user_uid, {
        full_name: fullName.trim(),
        home_area: homeArea.trim(),
        work_area: workArea.trim(),
        morning_time: morningTime,
        evening_time: eveningTime,
        preferred_language: language,
        preferred_modes: modes,
        accessibility_pref: accessPref,
      });
      onProfileUpdated(updated);
      setAppLanguage(language);
      setSavedMsg('Profile preferences saved.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to save profile.');
    } finally {
      setSaving(false);
    }
  };

  const updateAlertPref = async (patch: Partial<AlertPreferences>) => {
    if (!alertPrefs) return;
    const optimistic = { ...alertPrefs, ...patch };
    setAlertPrefs(optimistic);
    try {
      setAlertPrefs(await api.updateAlertPreferences(patch));
    } catch (err) {
      setAlertPrefs(alertPrefs);
      setError(err instanceof Error ? err.message : 'Unable to save alert preferences.');
    }
  };

  const handleDeleteAccount = async () => {
    setDeleting(true);
    try {
      await api.deleteProfile(profile.user_uid);
      onSignOut();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete account.');
      setDeleting(false);
    }
  };

  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="cp-eyebrow">Commuter Account</p>
          <h1 className="mt-1 text-3xl font-bold tracking-tight sm:text-4xl">{t(language, 'profile')}</h1>
        </div>
        <button
          type="button"
          onClick={onSignOut}
          className="inline-flex items-center gap-1.5 rounded-full border border-line bg-card px-3.5 py-1.5 text-[13px] font-bold text-ink hover:border-red-400/50 hover:text-packed-ink"
        >
          <LogOut className="h-3.5 w-3.5" /> {t(language, 'signOut')}
        </button>
      </div>

      {/* Identity Summary Card */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-3xl border border-line bg-card p-5">
        <div className="flex items-center gap-3.5">
          <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-sun text-lg font-bold text-ink">
            {profile.full_name.slice(0, 1).toUpperCase()}
          </div>
          <div>
            <div className="text-lg font-bold text-ink">{profile.full_name}</div>
            <div className="text-[13px] text-ink-muted">
              {profile.phone_masked || profile.email_masked || 'Local session'}
            </div>
          </div>
        </div>
        <span className="inline-flex items-center gap-1 rounded-full bg-mint px-3 py-1 text-[12.5px] font-bold text-moss">
          <ShieldCheck className="h-3.5 w-3.5" /> Privacy Protected
        </span>
      </div>

      <form onSubmit={handleSave} className="space-y-4 rounded-3xl border border-line bg-card p-5">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <label className="block">
            <span className="block text-[11.5px] font-bold uppercase tracking-wider text-ink-muted">Full Name</span>
            <div className="mt-1 flex items-center gap-2 rounded-xl border border-line bg-well px-3 py-2">
              <User className="h-3.5 w-3.5 text-moss" />
              <input
                type="text"
                required
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                className="w-full bg-transparent text-[13px] font-semibold text-ink focus:outline-none"
              />
            </div>
          </label>

          <label className="block">
            <span className="block text-[11.5px] font-bold uppercase tracking-wider text-ink-muted">Preferred Language</span>
            <select
              value={language}
              onChange={(e) => setLanguage(e.target.value as 'en' | 'ta' | 'te' | 'hi')}
              className="mt-1 w-full rounded-xl border border-line bg-well px-3 py-2 text-[13px] font-semibold text-ink focus:outline-none"
            >
              <option value="en">English</option>
              <option value="ta">தமிழ் (Tamil)</option>
              <option value="te">తెలుగు (Telugu)</option>
              <option value="hi">हिन्दी (Hindi)</option>
            </select>
          </label>

          <label className="block">
            <span className="block text-[11.5px] font-bold uppercase tracking-wider text-ink-muted">Saved Home Area</span>
            <input
              type="text"
              value={homeArea}
              onChange={(e) => setHomeArea(e.target.value)}
              placeholder="e.g., Tambaram"
              className="mt-1 w-full rounded-xl border border-line bg-well px-3 py-2 text-[13px] font-semibold text-ink focus:outline-none"
            />
          </label>

          <label className="block">
            <span className="block text-[11.5px] font-bold uppercase tracking-wider text-ink-muted">College / Workplace Area</span>
            <input
              type="text"
              value={workArea}
              onChange={(e) => setWorkArea(e.target.value)}
              placeholder="e.g., Guindy"
              className="mt-1 w-full rounded-xl border border-line bg-well px-3 py-2 text-[13px] font-semibold text-ink focus:outline-none"
            />
          </label>

          <label className="block">
            <span className="block text-[11.5px] font-bold uppercase tracking-wider text-ink-muted">Morning Commute</span>
            <input
              type="time"
              value={morningTime}
              onChange={(e) => setMorningTime(e.target.value)}
              className="mt-1 w-full rounded-xl border border-line bg-well px-3 py-2 text-[13px] font-semibold text-ink focus:outline-none"
            />
          </label>

          <label className="block">
            <span className="block text-[11.5px] font-bold uppercase tracking-wider text-ink-muted">Evening Commute</span>
            <input
              type="time"
              value={eveningTime}
              onChange={(e) => setEveningTime(e.target.value)}
              className="mt-1 w-full rounded-xl border border-line bg-well px-3 py-2 text-[13px] font-semibold text-ink focus:outline-none"
            />
          </label>
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div>
            <span className="block text-[11.5px] font-bold uppercase tracking-wider text-ink-muted">Preferred Transport Modes</span>
            <div className="mt-1.5 flex gap-2">
              {(['bus', 'metro', 'suburban_train'] as const).map((m) => (
                <button
                  key={m}
                  type="button"
                  onClick={() => toggleMode(m)}
                  className={`flex-1 rounded-xl py-2 text-[13px] font-bold transition ${
                    modes.includes(m)
                      ? 'bg-sun text-ink'
                      : 'border border-line bg-well text-ink-muted'
                  }`}
                >
                  {m === 'bus' ? 'Bus' : m === 'metro' ? 'Metro' : 'Train'}
                </button>
              ))}
              <div className="border-t border-line pt-4">
                <h3 className="text-sm font-bold">{t(language, 'whatsappNotifications')}</h3>
                {alertPrefs?.whatsapp_phone_masked && (
                  <p className="mt-1 text-xs text-ink-muted">Verified number: {alertPrefs.whatsapp_phone_masked}</p>
                )}
                {!alertPrefs?.whatsapp_verified && (
                  <div className="mt-3 grid gap-2">
                    <label className="text-xs font-bold uppercase text-ink-muted">
                      International phone number
                      <input
                        value={whatsappNumber}
                        onChange={(event) => setWhatsappNumber(event.target.value)}
                        placeholder="+91 98400 00000"
                        className="mt-1 h-11 w-full rounded-xl border border-line bg-well px-3 text-sm"
                      />
                    </label>
                    <label className="flex items-center gap-2 text-sm">
                      <input
                        type="checkbox"
                        checked={whatsappConsent}
                        onChange={(event) => setWhatsappConsent(event.target.checked)}
                        className="h-4 w-4"
                      />
                      I consent to WhatsApp journey notifications.
                    </label>
                    <button type="button" onClick={() => void startWhatsAppVerification()} className="h-11 rounded-xl border border-moss/40 bg-mint text-sm font-bold text-moss">
                      {t(language, 'sendOtp')}
                    </button>
                    <input
                      value={whatsappOtp}
                      onChange={(event) => setWhatsappOtp(event.target.value)}
                      inputMode="numeric"
                      placeholder="OTP"
                      className="h-11 rounded-xl border border-line bg-well px-3 text-sm"
                    />
                    <button type="button" onClick={() => void verifyWhatsApp()} className="h-11 rounded-xl bg-sun text-sm font-bold text-ink">
                      {t(language, 'verifyOtp')}
                    </button>
                  </div>
                )}
                {alertPrefs?.whatsapp_verified && (
                  <div className="mt-3 flex items-center justify-between">
                    <span className="text-sm font-semibold">WhatsApp alerts</span>
                    <button
                      type="button"
                      role="switch"
                      aria-checked={alertPrefs.whatsapp_opt_in}
                      onClick={() => void toggleWhatsApp()}
                      className={`relative h-7 w-12 rounded-full ${alertPrefs.whatsapp_opt_in ? 'bg-moss' : 'bg-[#d6d3d1]'}`}
                    >
                      <span className={`absolute top-1 h-5 w-5 rounded-full bg-white ${alertPrefs.whatsapp_opt_in ? 'left-6' : 'left-1'}`} />
                    </button>
                  </div>
                )}
                {whatsappStatus && <p className="mt-2 text-xs text-ink-muted">{whatsappStatus}</p>}
              </div>
            </div>
          </div>

          <label className="block">
            <span className="block text-[11.5px] font-bold uppercase tracking-wider text-ink-muted">Travel Needs</span>
            <select
              value={accessPref}
              onChange={(e) =>
                setAccessPref(e.target.value as 'standard' | 'seat_priority')
              }
              className="mt-1.5 w-full rounded-xl border border-line bg-well px-3 py-2 text-[13px] font-semibold text-ink focus:outline-none"
            >
              <option value="standard">No special needs</option>
              <option value="seat_priority">I need a seat or extra space</option>
            </select>
          </label>
        </div>

        {error && (
          <div className="rounded-xl border border-red-500/30 bg-red-50 p-3 text-[13px] text-packed-ink">{error}</div>
        )}
        {savedMsg && (
          <div className="flex items-center gap-1.5 rounded-xl border border-moss/40 bg-mint p-3 text-[13px] text-moss">
            <Check className="h-4 w-4" /> {savedMsg}
          </div>
        )}

        <button
          type="submit"
          disabled={saving}
          className="w-full rounded-2xl bg-sun px-5 py-3 text-sm font-bold text-ink hover:bg-sun-deep disabled:opacity-60"
        >
          {saving ? t(language, 'savePreferences') : t(language, 'savePreferences')}
        </button>
      </form>

      {alertPrefs && (
        <div className="space-y-3 rounded-3xl border border-line bg-card p-5">
          <div>
            <p className="text-[11.5px] font-bold uppercase tracking-wider text-ink-muted">{t(language, 'settings')}</p>
            <h2 className="mt-1 text-xl font-bold">{t(language, 'alertPreferences')}</h2>
          </div>
          {([
            ['route_disruption_enabled', 'Bus, train and metro disruptions'],
            ['departure_reminders_enabled', 'Significant departure reminders'],
            ['crowd_surge_enabled', 'Severe crowd surge warnings'],
          ] as const).map(([key, label]) => (
            <div key={key} className="flex items-center justify-between gap-4 border-t border-line py-3">
              <span className="text-sm font-semibold">{label}</span>
              <button
                type="button"
                role="switch"
                aria-checked={Boolean(alertPrefs[key])}
                onClick={() => void updateAlertPref({ [key]: !alertPrefs[key] })}
                className={`relative h-7 w-12 rounded-full ${alertPrefs[key] ? 'bg-moss' : 'bg-[#d6d3d1]'}`}
              >
                <span className={`absolute top-1 h-5 w-5 rounded-full bg-white transition-transform ${alertPrefs[key] ? 'left-6' : 'left-1'}`} />
              </button>
            </div>
          ))}
        </div>
      )}

      {/* Account Privacy & Subtle Data Information Area */}
      <div className="space-y-3 rounded-3xl border border-line bg-card p-5 text-[13px]">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <div className="font-bold text-ink">Account &amp; Privacy Controls</div>
          </div>
          <button
            type="button"
            disabled={deleting}
            onClick={() => void handleDeleteAccount()}
            className="inline-flex items-center gap-1.5 rounded-full border border-red-500/40 bg-red-500/10 px-3 py-1.5 text-[13px] font-bold text-packed-ink hover:bg-red-500/20"
          >
            <Trash2 className="h-3.5 w-3.5" /> {deleting ? 'Deleting...' : 'Delete Account'}
          </button>
        </div>

        <div className="flex items-center justify-between border-t border-line pt-3">
          <div>
            <div className="font-semibold text-ink">Data Information &amp; Diagnostics</div>
          </div>
          <button
            type="button"
            onClick={onOpenDiagnostics}
            className="inline-flex items-center gap-1 rounded-full border border-line bg-well px-3 py-1.5 text-[12.5px] font-bold text-moss hover:border-moss/40"
          >
            <Cpu className="h-3.5 w-3.5" /> Diagnostics
          </button>
        </div>
      </div>
    </section>
  );
}
