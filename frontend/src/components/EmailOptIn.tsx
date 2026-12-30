import { Mail } from 'lucide-react';
import type { EmailChoice } from '../services/emailAddress';

interface EmailOptInProps {
  choice: EmailChoice;
  onChange: (next: EmailChoice) => void;
}

/** "Send email alert" tick box. The email field appears once it is ticked. */
export function EmailOptIn({ choice, onChange }: EmailOptInProps) {
  return (
    <div className="space-y-2.5 rounded-2xl border border-line bg-well p-3.5">
      <label className="flex cursor-pointer items-center gap-2.5 text-sm font-semibold text-ink">
        <input
          type="checkbox"
          checked={choice.enabled}
          onChange={(e) => onChange({ ...choice, enabled: e.target.checked })}
          className="h-5 w-5 accent-moss"
        />
        <Mail className="h-4 w-4 text-moss" /> Send email alert
      </label>
      {choice.enabled && (
        <input
          type="email"
          maxLength={120}
          autoComplete="email"
          aria-label="Email ID for alerts"
          placeholder="Enter your email ID, such as you@gmail.com"
          value={choice.email}
          onChange={(e) => onChange({ ...choice, email: e.target.value })}
          className="h-11 w-full rounded-xl border border-line bg-card px-3.5 text-sm font-semibold text-ink"
        />
      )}
    </div>
  );
}
