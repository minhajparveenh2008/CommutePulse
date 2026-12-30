import { useState } from 'react';
import { Briefcase, Home } from 'lucide-react';
import { HUB_LIST } from '../config/hubs';
import { api } from '../services/api';
import { findUnknownArea } from '../services/places';
import type { CommuterProfile, TransportMode } from '../types/commutepulse';
import { FIELD, FormError, INPUT, LABEL, SubmitButton } from './AuthFields';

interface CommuteStepProps {
  profile: CommuterProfile;
  onDone: (profile: CommuterProfile) => void;
}

const MODES: { mode: TransportMode; label: string }[] = [
  { mode: 'bus', label: 'Bus' },
  { mode: 'metro', label: 'Metro' },
  { mode: 'suburban_train', label: 'Train' },
];

/** Second step of sign up. The account already exists, so this can be skipped and filled in later from the profile. */
export function CommuteStep({ profile, onDone }: CommuteStepProps) {
  const [home, setHome] = useState(profile.home_area ?? '');
  const [work, setWork] = useState(profile.work_area ?? '');
  const [morning, setMorning] = useState(profile.morning_time);
  const [evening, setEvening] = useState(profile.evening_time);
  const [modes, setModes] = useState<TransportMode[]>(profile.preferred_modes);
  const [needSpace, setNeedSpace] = useState(profile.accessibility_pref === 'seat_priority');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // At least one way to travel always stays selected.
  const toggleMode = (mode: TransportMode) =>
    setModes((prev) => (!prev.includes(mode) ? [...prev, mode] : prev.length > 1 ? prev.filter((m) => m !== mode) : prev));

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const areaError = await findUnknownArea(home, work);
      if (areaError) {
        setError(areaError);
        return;
      }
      const saved = await api.updateProfile(profile.user_uid, {
        home_area: home.trim(),
        work_area: work.trim(),
        morning_time: morning || profile.morning_time,
        evening_time: evening || profile.evening_time,
        preferred_modes: modes,
        accessibility_pref: needSpace ? 'seat_priority' : 'standard',
      });
      onDone(saved);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Something went wrong. Please try again.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <form onSubmit={handleSubmit} noValidate className="cp-card space-y-4 shadow-lg">
      <datalist id="commute-areas">
        {HUB_LIST.map((hub) => (
          <option key={hub} value={hub} />
        ))}
      </datalist>

      <div className="grid gap-4 sm:grid-cols-2">
        <label className="block min-w-0">
          <span className={LABEL}>Home area</span>
          <span className={`mt-1.5 ${FIELD}`}>
            <Home className="h-4 w-4 shrink-0 text-moss" />
            <input list="commute-areas" autoComplete="off" value={home} onChange={(e) => setHome(e.target.value)} placeholder="e.g., Tambaram" className={INPUT} />
          </span>
        </label>
        <label className="block min-w-0">
          <span className={LABEL}>College / work</span>
          <span className={`mt-1.5 ${FIELD}`}>
            <Briefcase className="h-4 w-4 shrink-0 text-moss" />
            <input list="commute-areas" autoComplete="off" value={work} onChange={(e) => setWork(e.target.value)} placeholder="e.g., Guindy" className={INPUT} />
          </span>
        </label>
      </div>

      <div className="grid grid-cols-2 gap-3 sm:gap-4">
        <label className="block min-w-0">
          <span className={LABEL}>Leave home</span>
          <span className={`mt-1.5 ${FIELD}`}>
            <input type="time" value={morning} onChange={(e) => setMorning(e.target.value)} className={INPUT} />
          </span>
        </label>
        <label className="block min-w-0">
          <span className={LABEL}>Head back</span>
          <span className={`mt-1.5 ${FIELD}`}>
            <input type="time" value={evening} onChange={(e) => setEvening(e.target.value)} className={INPUT} />
          </span>
        </label>
      </div>

      <div role="group" aria-label="How do you travel?">
        <span className={LABEL}>How do you travel?</span>
        <div className="mt-1.5 grid grid-cols-3 gap-2">
          {MODES.map(({ mode, label }) => (
            <button
              key={mode}
              type="button"
              aria-pressed={modes.includes(mode)}
              onClick={() => toggleMode(mode)}
              className={`h-11 rounded-2xl border text-sm font-bold transition ${
                modes.includes(mode) ? 'border-sun bg-sun text-ink' : 'border-line bg-well text-ink-muted'
              }`}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      <label className="flex cursor-pointer items-center gap-3 rounded-2xl border border-line bg-well px-3.5 py-3">
        <input type="checkbox" checked={needSpace} onChange={(e) => setNeedSpace(e.target.checked)} className="h-5 w-5 shrink-0 accent-moss" />
        <span className="text-sm">
          <span className="block font-bold">I need a seat or extra space</span>
          <span className="block text-[13px] text-ink-muted">We'll favour less crowded trips for you.</span>
        </span>
      </label>

      <FormError text={error} />
      <SubmitButton busy={saving}>Save and Start</SubmitButton>
      <button type="button" disabled={saving} onClick={() => onDone(profile)} className="h-10 w-full text-sm font-bold text-ink-soft underline underline-offset-2">
        Skip for now
      </button>
    </form>
  );
}
