import { useEffect, useRef, useState } from 'react';
import { ArrowUpRight, Bell, LayoutGrid, Map as MapIcon, Route, TicketCheck, TrainFront, UserCircle2, X } from 'lucide-react';
import type { ScreenTab } from '../types/commutepulse';
import { getAppLanguage, t } from '../i18n';

interface SideMenuProps {
  open: boolean;
  activeTab: ScreenTab;
  unreadAlertsCount: number;
  isConductor: boolean;
  onSelectTab: (tab: ScreenTab) => void;
  onClose: () => void;
}

const BASE_NAV_ITEMS: Array<{ id: Exclude<ScreenTab, 'model_lab'>; label: string; icon: typeof Bell }> = [
  { id: 'home', label: 'Explore', icon: LayoutGrid },
  { id: 'map', label: 'Crowd Map', icon: MapIcon },
  { id: 'coach', label: 'Coach X-Ray', icon: TrainFront },
  { id: 'journeys', label: 'My Commute', icon: Route },
  { id: 'alerts', label: 'Alerts', icon: Bell },
  { id: 'profile', label: 'Profile', icon: UserCircle2 },
];

export function BrandMark() {
  return (
    <span className="flex h-9 w-8 shrink-0 items-center justify-center rounded-[8px] bg-sun text-ink">
      <Route className="h-4.5 w-4.5" />
    </span>
  );
}

/** Page navigation on every screen size. Hidden until the menu button in the top bar opens it. */
export function SideMenu({ open, activeTab, unreadAlertsCount, isConductor, onSelectTab, onClose }: SideMenuProps) {
  const [language, setLanguage] = useState(getAppLanguage());
  useEffect(() => {
    const update = (event: Event) => setLanguage((event as CustomEvent).detail);
    window.addEventListener('commutepulse-language', update);
    return () => window.removeEventListener('commutepulse-language', update);
  }, []);
  const closeRef = useRef<HTMLButtonElement>(null);

  // While open: Escape closes it, the page behind does not scroll, and the menu button gets the focus back afterwards.
  useEffect(() => {
    if (!open) return undefined;
    const openedFrom = document.activeElement as HTMLElement | null;
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    document.addEventListener('keydown', onKey);
    document.documentElement.style.overflow = 'hidden';
    closeRef.current?.focus();
    return () => {
      document.removeEventListener('keydown', onKey);
      document.documentElement.style.overflow = '';
      openedFrom?.focus();
    };
  }, [open, onClose]);

  if (!open) return null;
  const currentTab = activeTab === 'model_lab' ? 'profile' : activeTab;
  const navItems = isConductor
    ? [
        ...BASE_NAV_ITEMS.slice(0, 3),
        { id: 'etm' as const, label: 'Conductor ETM', icon: TicketCheck },
        ...BASE_NAV_ITEMS.slice(3),
      ]
    : BASE_NAV_ITEMS;
  return (
    <div className="fixed inset-0 z-[1200]" role="dialog" aria-modal="true" aria-label="Menu">
      <div className="cp-fade absolute inset-0 bg-ink/50" onClick={onClose} aria-hidden="true" />
      <aside className="cp-slide absolute inset-y-0 left-0 flex w-[min(300px,86vw)] flex-col overflow-y-auto bg-night px-4 pb-6 pt-[max(1rem,env(safe-area-inset-top))] shadow-2xl">
        <div className="flex items-center justify-between">
          <span className="flex items-center gap-2 text-xl font-bold tracking-tight text-white">
            <BrandMark />
            <span>Commute<span className="text-sun">Pulse</span></span>
          </span>
          <button
            ref={closeRef}
            type="button"
            aria-label="Close menu"
            onClick={onClose}
            className="flex h-11 w-11 items-center justify-center rounded-2xl border border-night-line text-white hover:border-sun/60"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <nav aria-label="Primary commuter navigation" className="mt-6 grid gap-1.5">
          {navItems.map(({ id, label, icon: Icon }) => {
            const active = currentTab === id;
            return (
              <button
                key={id}
                type="button"
                aria-label={label}
                aria-current={active ? 'page' : undefined}
                onClick={() => {
                  onSelectTab(id);
                  onClose();
                }}
                className={`flex h-12 items-center gap-3.5 rounded-2xl px-4 text-[15px] font-semibold transition ${
                  active ? 'bg-sun text-ink' : 'text-white/85 hover:bg-white/8 hover:text-white'
                }`}
              >
                <Icon className="h-5 w-5 shrink-0" />
                {t(language, id === 'home' ? 'explore' : id === 'map' ? 'crowdMap' : id === 'coach' ? 'coachXray' : id === 'etm' ? 'etm' : id === 'journeys' ? 'journeys' : id === 'alerts' ? 'alerts' : 'profile')}
                {id === 'alerts' && unreadAlertsCount > 0 && !active && <span aria-hidden="true" className="ml-auto h-2 w-2 rounded-full bg-sun" />}
              </button>
            );
          })}
        </nav>

        <div className="mt-auto pt-6">
          <div className="rounded-3xl border border-night-line bg-[#24291f] p-4">
            <ArrowUpRight className="h-5 w-5 text-sun" />
            <p className="mt-2 text-base font-bold text-white">Outsmart the rush.</p>
            <p className="mt-1 text-sm leading-relaxed text-white/75">A little local intelligence. A lot more room to breathe.</p>
          </div>
        </div>
      </aside>
    </div>
  );
}
