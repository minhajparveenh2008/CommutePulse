import type { EmailDelivery } from '../types/commutepulse';

const TITLES: Record<EmailDelivery['status'], string> = {
  sent: 'Email sent',
  preview: 'Email preview (not sent)',
  failed: 'Email failed',
};

/** What happened to an email, with its full text. Shown on both light and dark cards. */
export function EmailDeliveryNote({ delivery }: { delivery: EmailDelivery }) {
  return (
    <div role="status" className="rounded-2xl border border-line bg-well p-4 text-sm text-ink">
      <p>
        <strong>{TITLES[delivery.status]}.</strong> {delivery.detail}
      </p>
      <details className="mt-2">
        <summary className="cursor-pointer font-semibold text-moss">Show the email</summary>
        <p className="mt-2 font-semibold">{delivery.subject}</p>
        <p className="mt-1 whitespace-pre-line break-words text-ink-soft">{delivery.message}</p>
      </details>
    </div>
  );
}
