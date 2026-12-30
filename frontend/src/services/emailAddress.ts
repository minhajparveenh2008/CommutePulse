const ADDRESS_KEY = 'cp_alert_email';
const AUTO_KEY = 'cp_email_on_plan';

export const EMAIL_PATTERN = '[^@\\s]+@[^@\\s]+\\.[^@\\s]+';

/** The commuter's email alert choice, remembered on this device only. */
export interface EmailChoice {
  enabled: boolean;
  email: string;
}

export function isEmail(text: string): boolean {
  return new RegExp(`^${EMAIL_PATTERN}$`).test(text.trim());
}

/** The address last used for alerts. */
export function rememberedEmail(): string {
  return rememberedEmailChoice().email;
}

export function rememberedEmailChoice(): EmailChoice {
  try {
    const email = window.localStorage.getItem(ADDRESS_KEY) ?? '';
    const saved = window.localStorage.getItem(AUTO_KEY);
    // Someone who already gave an address for alerts gets them until they untick the box.
    return { enabled: saved === null ? email !== '' : saved === '1', email };
  } catch {
    return { enabled: false, email: '' };
  }
}

export function rememberEmail(email: string): void {
  try {
    window.localStorage.setItem(ADDRESS_KEY, email.trim());
  } catch {
    // Storage can be blocked; the email still works for this visit.
  }
}

export function rememberEmailChoice(choice: EmailChoice): void {
  try {
    window.localStorage.setItem(AUTO_KEY, choice.enabled ? '1' : '0');
  } catch {
    // Same as above.
  }
  if (choice.enabled) rememberEmail(choice.email);
}

/** On sign-out, so the next person on this device does not send mail to the previous one. */
export function forgetEmail(): void {
  try {
    window.localStorage.removeItem(ADDRESS_KEY);
    window.localStorage.removeItem(AUTO_KEY);
  } catch {
    // Nothing was stored.
  }
}
