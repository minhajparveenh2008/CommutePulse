import { useState } from 'react';
import { Mail, Phone, Route, User } from 'lucide-react';
import { api, ApiError } from '../services/api';
import { isEmail } from '../services/emailAddress';
import type { CommuterProfile } from '../types/commutepulse';
import { FIELD, FormError, INPUT, LABEL, PasswordField, SubmitButton } from './AuthFields';
import { CommuteStep } from './CommuteStep';
import { VehicleRow } from './VehicleIcon';

interface WelcomeAuthScreenProps {
  onSignedIn: (profile: CommuterProfile) => void;
}

type View = 'login' | 'signup' | 'set-password';

const MIN_PASSWORD = 8; // same as PASSWORD_MIN_LENGTH in the backend settings

const HEADINGS: Record<View, { title: string; note: string }> = {
  login: { title: 'Welcome to CommutePulse', note: 'Your everyday journey, made smarter.' },
  signup: { title: 'Create your account', note: 'It takes less than a minute.' },
  'set-password': { title: 'Choose a password', note: 'Your account does not have one yet. You will use it to log in from now on.' },
};

const SUBMIT_TEXT: Record<View, string> = { login: 'Log In', signup: 'Continue', 'set-password': 'Save and Log In' };

export function WelcomeAuthScreen({ onSignedIn }: WelcomeAuthScreenProps) {
  const [view, setView] = useState<View>('login');
  /** Set once sign up has made the account; the commute step follows. */
  const [newProfile, setNewProfile] = useState<CommuterProfile | null>(null);
  const [channel, setChannel] = useState<'mobile' | 'email'>('mobile');
  const [fullName, setFullName] = useState('');
  const [phone, setPhone] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const openView = (next: View) => {
    setView(next);
    setPassword('');
    setError(null);
  };

  const problem = () => {
    if (view === 'signup' && fullName.trim().length < 2) return 'Please enter your full name.';
    if (channel === 'mobile' && phone.replace(/\D/g, '').length < 10) return 'Please enter a 10-digit mobile number.';
    if (channel === 'email' && !isEmail(email.trim())) return 'Please enter a valid email address.';
    if (!password) return 'Please enter your password.';
    if (view !== 'login' && password.length < MIN_PASSWORD) return `Please use at least ${MIN_PASSWORD} characters for your password.`;
    return null;
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const found = problem();
    setError(found);
    if (found) return;

    const contact = channel === 'mobile' ? { phone_number: phone.trim() } : { email: email.trim() };
    setSubmitting(true);
    try {
      if (view === 'signup') {
        const res = await api.signUp({ full_name: fullName.trim(), ...contact, password, privacy_consent: true });
        window.localStorage.setItem('commutepulse_access_token', res.access_token);
        setNewProfile(res.profile);
      } else {
        const res = await api.logIn({ ...contact, password, set_password: view === 'set-password' });
        window.localStorage.setItem('commutepulse_access_token', res.access_token);
        onSignedIn(res.profile);
      }
    } catch (err) {
      if (view === 'login' && err instanceof ApiError && err.status === 409) {
        // This account was made before passwords existed.
        openView('set-password');
        return;
      }
      setError(err instanceof Error ? err.message : 'Something went wrong. Please try again.');
    } finally {
      setSubmitting(false);
    }
  };

  const heading = newProfile ? { title: 'Your commute', note: 'Tell us your usual trip. You can change it any time.' } : HEADINGS[view];
  const choosingPassword = view !== 'login';

  return (
    <div className="flex min-h-svh flex-col bg-canvas text-ink lg:grid lg:grid-cols-2">
      <div className="flex flex-col gap-5 bg-sun px-5 pb-6 pt-[max(1.25rem,env(safe-area-inset-top))] sm:px-12 sm:py-10 lg:justify-between lg:gap-10 lg:p-12">
        <div className="flex items-center gap-2.5 text-xl font-bold">
          <span className="flex h-9 w-8 items-center justify-center rounded-[8px] bg-night text-sun">
            <Route className="h-4.5 w-4.5" />
          </span>
          CommutePulse
        </div>
        <div>
          <p className="text-[11px] font-bold uppercase tracking-[0.06em] sm:text-[12px] sm:tracking-[0.14em]">The city moves. You move smarter.</p>
          <p className="mt-3 text-3xl font-bold leading-[1.2] tracking-tight sm:text-5xl lg:mt-4 lg:text-6xl lg:leading-[1.1]">
            Your ride.
            <br />
            Minus the rush.
          </p>
          <p className="mt-3 max-w-sm text-[15px] text-ink-soft lg:mt-4 lg:text-base">Bus, local or metro. Find your room to breathe.</p>
        </div>
        <VehicleRow />
      </div>

      <div className="mx-auto w-full max-w-lg space-y-5 px-4 py-7 sm:px-8 lg:self-center">
        <div>
          {(newProfile || view === 'signup') && <StepMarker step={newProfile ? 2 : 1} />}
          <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">{heading.title}</h1>
          <p className="mt-1 text-[15px] text-ink-muted">{heading.note}</p>
        </div>

        {newProfile ? (
          <CommuteStep profile={newProfile} onDone={onSignedIn} />
        ) : (
          <form onSubmit={handleSubmit} noValidate className="cp-card space-y-4 shadow-lg">
            {view === 'signup' && (
              <label className="block">
                <span className={LABEL}>Full name</span>
                <span className={`mt-1.5 ${FIELD}`}>
                  <User className="h-4 w-4 shrink-0 text-moss" />
                  <input type="text" autoComplete="name" value={fullName} onChange={(e) => setFullName(e.target.value)} placeholder="e.g., Nayani R." className={INPUT} />
                </span>
              </label>
            )}

            <div>
              <div className="mb-1.5 flex items-center justify-between">
                <span className={LABEL}>{channel === 'mobile' ? 'Mobile number' : 'Email'}</span>
                <div className="flex gap-1 rounded-full bg-well p-1" role="group" aria-label="Use mobile or email">
                  {(['mobile', 'email'] as const).map((c) => (
                    <button
                      key={c}
                      type="button"
                      aria-pressed={channel === c}
                      onClick={() => {
                        setChannel(c);
                        setError(null);
                      }}
                      className={`rounded-full px-3 py-1.5 text-[12.5px] font-bold transition ${channel === c ? 'bg-sun text-ink' : 'text-ink-muted'}`}
                    >
                      {c === 'mobile' ? 'Mobile' : 'Email'}
                    </button>
                  ))}
                </div>
              </div>
              <div className={FIELD}>
                {channel === 'mobile' ? (
                  <>
                    <Phone className="h-4 w-4 shrink-0 text-moss" />
                    <input type="tel" autoComplete="tel" aria-label="Mobile number" value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="+91 98400 00000" className={INPUT} />
                  </>
                ) : (
                  <>
                    <Mail className="h-4 w-4 shrink-0 text-moss" />
                    <input type="email" autoComplete="email" aria-label="Email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" className={INPUT} />
                  </>
                )}
              </div>
            </div>

            <PasswordField
              key={view}
              value={password}
              onChange={setPassword}
              isNew={choosingPassword}
              hint={choosingPassword ? `At least ${MIN_PASSWORD} characters.` : undefined}
            />

            <FormError text={error} />
            <SubmitButton busy={submitting}>{SUBMIT_TEXT[view]}</SubmitButton>

            <p className="text-center text-sm text-ink-soft">
              {view === 'login' ? "Don't have an account?" : view === 'signup' ? 'Already have an account?' : 'Not your account?'}{' '}
              <button
                type="button"
                onClick={() => openView(view === 'login' ? 'signup' : 'login')}
                className="cp-tap font-bold text-moss underline underline-offset-2"
              >
                {view === 'login' ? 'Sign up' : view === 'signup' ? 'Log in' : 'Go back'}
              </button>
            </p>
          </form>
        )}
      </div>
    </div>
  );
}

function StepMarker({ step }: { step: 1 | 2 }) {
  return (
    <div className="mb-4">
      <p className="text-[13px] font-bold text-ink-muted">Step {step} of 2</p>
      <div className="mt-1.5 grid grid-cols-2 gap-1.5" aria-hidden="true">
        <span className="h-1.5 rounded-full bg-sun" />
        <span className={`h-1.5 rounded-full ${step === 2 ? 'bg-sun' : 'bg-line'}`} />
      </div>
    </div>
  );
}
