import { useState } from 'react';
import { Eye, EyeOff, Lock } from 'lucide-react';

/** Look shared by the log in form and both sign up steps. */
export const FIELD = 'flex h-12 items-center gap-2.5 rounded-2xl border border-line bg-well px-3.5 focus-within:border-ink';
export const INPUT = 'w-full min-w-0 bg-transparent text-sm font-semibold text-ink placeholder:text-ink-muted focus:outline-none';
export const LABEL = 'text-[12.5px] font-bold uppercase tracking-wider text-ink-muted';

interface PasswordFieldProps {
  value: string;
  onChange: (value: string) => void;
  /** True when choosing a new password, so the browser offers to save it. */
  isNew: boolean;
  hint?: string;
}

export function PasswordField({ value, onChange, isNew, hint }: PasswordFieldProps) {
  const [shown, setShown] = useState(false);
  const Icon = shown ? EyeOff : Eye;
  return (
    <div>
      <span className={LABEL}>Password</span>
      <div className={`mt-1.5 ${FIELD}`}>
        <Lock className="h-4 w-4 shrink-0 text-moss" />
        <input
          type={shown ? 'text' : 'password'}
          aria-label="Password"
          autoComplete={isNew ? 'new-password' : 'current-password'}
          maxLength={128}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder={isNew ? 'Choose a password' : 'Your password'}
          className={INPUT}
        />
        <button type="button" aria-label={shown ? 'Hide password' : 'Show password'} onClick={() => setShown((v) => !v)} className="cp-tap shrink-0 text-ink-muted">
          <Icon className="h-4.5 w-4.5" />
        </button>
      </div>
      {hint && <p className="mt-1.5 text-[13px] text-ink-muted">{hint}</p>}
    </div>
  );
}

export function FormError({ text }: { text: string | null }) {
  if (!text) return null;
  return (
    <p role="alert" className="rounded-2xl border border-red-500/30 bg-red-50 p-3 text-[13px] text-packed-ink">{text}</p>
  );
}

export function SubmitButton({ busy, children }: { busy: boolean; children: string }) {
  return (
    <button
      type="submit"
      disabled={busy}
      className="h-12 w-full rounded-2xl bg-sun px-5 text-[15px] font-bold text-ink transition hover:bg-sun-deep disabled:opacity-60"
    >
      {busy ? 'Please wait...' : children}
    </button>
  );
}
