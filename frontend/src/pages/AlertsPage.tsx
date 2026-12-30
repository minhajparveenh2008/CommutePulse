import { useEffect, useState } from 'react';
import { AlertTriangle, Bell, BellRing, Route as RouteIcon } from 'lucide-react';
import { api } from '../services/api';
import { getAppLanguage, t } from '../i18n';
import type {
  AlertItem,
  ScenarioState,
  SelectedJourneyContext,
} from '../types/commutepulse';

interface AlertsPageProps {
  scenario: ScenarioState;
  journey?: SelectedJourneyContext;
  onAlertsUpdated: (count: number) => void;
}

export function AlertsPage({ scenario, onAlertsUpdated }: AlertsPageProps) {
  const language = getAppLanguage();
  const [alerts, setAlerts] = useState<AlertItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    setLoading(true);
    api
      .getAlerts()
      .then((res) => {
        const importantCategories = new Set([
          'route_disruption',
          'bus_disruption',
          'train_disruption',
          'metro_disruption',
          'significant_delay',
          'route_change',
          'service_status',
        ]);
        setAlerts(res.alerts.filter((a) =>
          importantCategories.has(a.category) ||
          /disruption|delay|route change|service/i.test(`${a.title} ${a.message}`),
        ));
        onAlertsUpdated(res.alerts.filter((a) => !a.is_read).length);
      })
      .catch((err) => setError(err instanceof Error ? err.message : 'Unable to load alerts.'))
      .finally(() => setLoading(false));
  }, [scenario.scenario]);

  return (
    <section className="space-y-6">
      <div>
        <p className="cp-eyebrow">{t(language, 'alerts')}</p>
        <h1 className="mt-1 text-3xl font-bold tracking-tight sm:text-4xl">{t(language, 'alerts')}</h1>
      </div>

      {error && (
        <div className="rounded-2xl border border-red-500/30 bg-red-50 p-3 text-[13px] text-packed-ink">{error}</div>
      )}

      <div className="rounded-3xl border border-line bg-card p-5">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 className="flex items-center gap-2 text-lg font-bold text-ink">
            <BellRing className="h-4 w-4 text-moss" /> Alert &amp; Delivery History
          </h2>
          <span className="text-[12.5px] text-ink-muted">{alerts.length} alerts</span>
        </div>
        {loading ? (
          <p className="text-[13px] text-ink-muted">Loading alerts...</p>
        ) : alerts.length === 0 ? (
          <p className="text-[13px] text-ink-muted">No active alerts matching enabled preferences.</p>
        ) : (
          <div className="max-h-[520px] space-y-2.5 overflow-y-auto pr-1">
            {alerts.map((a) => (
              <div key={a.id} className="rounded-2xl border border-line bg-well p-3.5">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="flex items-center gap-2">
                    {a.severity === 'critical' ? (
                      <AlertTriangle className="h-4 w-4 shrink-0 text-packed-ink" />
                    ) : a.category === 'alternative_departure' ? (
                      <RouteIcon className="h-4 w-4 shrink-0 text-moss" />
                    ) : (
                      <Bell className="h-4 w-4 shrink-0 text-sky-800" />
                    )}
                    <span className="text-[13px] font-bold text-ink">{a.title}</span>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <span className="rounded-full bg-mint px-2 py-0.5 text-[11.5px] font-bold text-moss">
                      {a.category === 'email_alert' ? 'Emailed' : 'In-App Delivered'}
                    </span>
                    <span className="rounded-full bg-ink/8 px-2 py-0.5 text-[11.5px] font-semibold text-ink-soft">
                      {a.source}
                    </span>
                  </div>
                </div>
                <p className="mt-1.5 whitespace-pre-line text-[13px] text-ink-soft">{a.message}</p>
                <div className="mt-1 flex items-center justify-between text-[11.5px] text-ink-muted">
                  <span>Category: {a.category.replace(/_/g, ' ')}</span>
                  <span>{new Date(a.created_at).toLocaleString()}</span>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}
