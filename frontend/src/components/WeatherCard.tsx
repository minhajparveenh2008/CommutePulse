import { useState } from 'react';
import {
  ChevronDown,
  ChevronUp,
  Cloud,
  CloudDrizzle,
  CloudLightning,
  CloudRain,
  Droplets,
  MapPin,
  RefreshCw,
  Sun,
  Umbrella,
  Wind,
} from 'lucide-react';
import type { WeatherLiveResponse } from '../types/commutepulse';

interface WeatherCardProps {
  weather: WeatherLiveResponse | null;
  loading?: boolean;
  onRefresh: () => void;
  refreshing?: boolean;
  onOpenWeatherMap?: () => void;
}

function WeatherGlyph({ condition }: { condition: string }) {
  const c = condition.toLowerCase();
  if (c.includes('thunder')) return <CloudLightning className="h-6 w-6 text-moderate-ink" />;
  if (c.includes('heavy rain') || c.includes('rain')) return <CloudRain className="h-6 w-6 text-sky-800" />;
  if (c.includes('drizzle')) return <CloudDrizzle className="h-6 w-6 text-sky-800" />;
  if (c.includes('cloud') || c.includes('overcast') || c.includes('fog')) return <Cloud className="h-6 w-6 text-ink-soft" />;
  return <Sun className="h-6 w-6 text-moss" />;
}

export function WeatherCard({ weather, loading, onRefresh, refreshing, onOpenWeatherMap }: WeatherCardProps) {
  const [expanded, setExpanded] = useState(false);

  if (loading && !weather) {
    return (
      <div className="animate-pulse rounded-3xl border border-line bg-card p-5">
        <div className="h-4 w-40 rounded bg-ink/8" />
        <div className="mt-3 h-10 w-56 rounded bg-ink/8" />
      </div>
    );
  }

  if (!weather) {
    return (
      <div className="rounded-3xl border border-line bg-card p-4 text-[13px] text-ink-muted">
        Weather telemetry currently unavailable. Road &amp; rail routing remain active.
      </div>
    );
  }

  const cur = weather.current;
  const freshLabel = (weather.weather_freshness || weather.open_meteo_status || 'UNAVAILABLE').toUpperCase();
  const freshTone =
    freshLabel === 'LIVE'
      ? 'bg-mint text-moss border-moss/40'
      : freshLabel === 'STALE'
        ? 'bg-red-500/15 text-packed-ink border-red-500/30'
        : 'bg-sky-500/15 text-sky-800 border-sky-500/30';

  const rainNow = Math.max(cur.rain_mm, cur.station_precip_mm);

  return (
    <div className="cp-card">
      <h2 className="mb-4 text-xl font-bold">The city pulse</h2>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-center gap-3.5">
          <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-well ring-1 ring-line">
            <WeatherGlyph condition={cur.condition} />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[12.5px] font-bold uppercase tracking-wider text-ink-muted">
                Chennai Weather
              </span>
              <span className={`rounded-full border px-2 py-0.5 text-[11.5px] font-bold uppercase ${freshTone}`}>
                {freshLabel}
              </span>
            </div>
            <div className="mt-0.5 flex flex-wrap items-baseline gap-2">
              <span className="text-2xl font-bold tracking-tight text-ink">
                {cur.temperature_c.toFixed(1)}°C
              </span>
              <span className="text-[13px] font-semibold text-ink-soft">{cur.condition}</span>
              {cur.feels_like_c !== undefined && cur.feels_like_c !== null && (
                <span className="text-[12.5px] text-ink-muted">· Feels like {cur.feels_like_c.toFixed(1)}°C</span>
              )}
            </div>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {onOpenWeatherMap && weather.chennai_stations.length > 0 && (
            <button
              type="button"
              onClick={onOpenWeatherMap}
              className="inline-flex items-center gap-1 rounded-full border border-line bg-well px-3 py-1.5 text-[12.5px] font-semibold text-ink-soft hover:border-moss/40 hover:text-ink"
            >
              <MapPin className="h-3 w-3 text-moss" />
              Stations ({weather.chennai_stations.length})
            </button>
          )}
          <button
            type="button"
            disabled={refreshing}
            onClick={onRefresh}
            aria-label="Refresh weather"
            className="inline-flex items-center gap-1 rounded-full border border-line bg-well px-3 py-1.5 text-[12.5px] font-bold text-moss hover:border-moss/40 disabled:opacity-60"
          >
            <RefreshCw className={`h-3 w-3 ${refreshing ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        </div>
      </div>

      {/* Key Metrics Grid */}
      <div className="mt-3.5 grid grid-cols-2 gap-2 sm:grid-cols-4">
        <div className="flex items-center gap-2 rounded-2xl bg-well px-3 py-2">
          <Droplets className="h-4 w-4 text-sky-800" />
          <div>
            <div className="text-[11.5px] text-ink-muted">Humidity</div>
            <div className="text-[13px] font-bold text-ink">{Math.round(cur.humidity_pct)}%</div>
          </div>
        </div>
        <div className="flex items-center gap-2 rounded-2xl bg-well px-3 py-2">
          <Wind className="h-4 w-4 text-ink-soft" />
          <div>
            <div className="text-[11.5px] text-ink-muted">Wind</div>
            <div className="text-[13px] font-bold text-ink">
              {cur.wind_speed_kmh !== undefined && cur.wind_speed_kmh !== null ? `${cur.wind_speed_kmh} km/h` : 'N/A'}
            </div>
          </div>
        </div>
        <div className="flex items-center gap-2 rounded-2xl bg-well px-3 py-2">
          <CloudRain className="h-4 w-4 text-sky-800" />
          <div>
            <div className="text-[11.5px] text-ink-muted">Rainfall</div>
            <div className="text-[13px] font-bold text-ink">{rainNow.toFixed(1)} mm</div>
          </div>
        </div>
        <div className="flex items-center gap-2 rounded-2xl bg-well px-3 py-2">
          <Umbrella className="h-4 w-4 text-moss" />
          <div>
            <div className="text-[11.5px] text-ink-muted">Rain Prob</div>
            <div className="text-[13px] font-bold text-ink">
              {cur.rain_probability_pct !== undefined && cur.rain_probability_pct !== null
                ? `${cur.rain_probability_pct}%`
                : 'N/A'}
            </div>
          </div>
        </div>
      </div>

      {/* Expand toggle */}
      <div className="mt-3 flex justify-end text-[12.5px]">
        {weather.hourly_forecast.length > 0 && (
          <button
            type="button"
            onClick={() => setExpanded((v) => !v)}
            className="cp-tap inline-flex items-center gap-1 font-bold text-moss hover:underline"
          >
            {expanded ? 'Hide 24h Forecast' : '24h Forecast & Daily'}
            {expanded ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
          </button>
        )}
      </div>

      {/* Expandable 24-Hour Hourly & Daily Forecast */}
      {expanded && (
        <div className="mt-3 space-y-3 border-t border-line pt-3">
          <div>
            <div className="mb-1.5 flex items-center justify-between text-[11.5px] font-bold uppercase tracking-wider text-ink-muted">
              <span>Next 24 Hours (Open-Meteo Forecast)</span>
              <span className="rounded bg-sky-500/15 px-1.5 py-0.5 text-sky-800">FORECAST</span>
            </div>
            <div className="flex gap-2 overflow-x-auto pb-1.5">
              {weather.hourly_forecast.slice(0, 24).map((h, i) => (
                <div
                  key={`${h.time}-${i}`}
                  className="min-w-[82px] shrink-0 rounded-2xl border border-line bg-well px-2.5 py-2 text-center"
                >
                  <div className="text-[11.5px] font-semibold text-ink-muted">{h.time}</div>
                  <div className="mt-0.5 text-sm font-bold text-ink">
                    {h.temp_c !== null ? `${Math.round(h.temp_c)}°C` : '--'}
                  </div>
                  <div className="text-[11.5px] text-ink-soft truncate">{h.condition || 'Clear'}</div>
                  <div className={`mt-0.5 text-[11.5px] font-bold ${h.rain_mm > 0 ? 'text-sky-800' : 'text-ink-muted'}`}>
                    {h.rain_mm} mm{h.rain_prob_pct != null ? ` · ${h.rain_prob_pct}%` : ''}
                  </div>
                  {h.wind_kmh != null && (
                    <div className="text-[11.5px] text-ink-muted">{h.wind_kmh} km/h</div>
                  )}
                </div>
              ))}
            </div>
          </div>

          {weather.daily_forecast && weather.daily_forecast.length > 0 && (
            <div>
              <div className="mb-1.5 text-[11.5px] font-bold uppercase tracking-wider text-ink-muted">
                Daily Outlook (Forecast)
              </div>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                {weather.daily_forecast.map((d) => (
                  <div
                    key={d.date}
                    className="flex items-center justify-between rounded-2xl border border-line bg-well px-3 py-2 text-[13px]"
                  >
                    <div>
                      <div className="font-bold text-ink">{d.date}</div>
                      <div className="text-[11.5px] text-ink-muted">{d.condition}</div>
                    </div>
                    <div className="text-right">
                      <div className="font-bold text-moss">
                        {d.temp_min_c != null ? Math.round(d.temp_min_c) : '--'}° /{' '}
                        {d.temp_max_c != null ? Math.round(d.temp_max_c) : '--'}°C
                      </div>
                      <div className="text-[11.5px] text-sky-800">
                        {d.rain_sum_mm} mm · {d.rain_prob_max_pct ?? 0}%
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
