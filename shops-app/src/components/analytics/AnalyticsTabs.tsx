import React from 'react';
import { Link, useLocation } from 'react-router-dom';
import {
  LayoutDashboard,
  Users,
  Store,
  Layers,
  Activity,
  Sparkles,
  ShieldCheck,
} from 'lucide-react';

export const ANALYTICS_TABS = [
  {
    id: 'overview',
    label: 'Marketplace Overview',
    href: '/admin-dashboard/analytics?tab=overview',
    icon: LayoutDashboard,
    badge: null,
  },
  {
    id: 'buyers',
    label: 'Buyer Analytics',
    href: '/admin-dashboard/analytics?tab=buyers',
    icon: Users,
    badge: null,
  },
  {
    id: 'sellers',
    label: 'Seller Analytics',
    href: '/admin-dashboard/analytics?tab=sellers',
    icon: Store,
    badge: null,
  },
  {
    id: 'platform',
    label: 'Platform Analytics',
    href: '/admin-dashboard/analytics?tab=platform',
    icon: Layers,
    badge: null,
  },
  {
    id: 'ga4',
    label: 'GA4 & GTM Telemetry',
    href: '/admin-dashboard/analytics?tab=ga4',
    icon: Activity,
    badge: 'Live',
  },
  {
    id: 'assistant',
    label: 'AI Analytics Assistant',
    href: '/admin-dashboard/analytics?tab=assistant',
    icon: Sparkles,
    badge: 'AI',
  },
  {
    id: 'access',
    label: 'Team Access',
    href: '/admin-dashboard/analytics?tab=access',
    icon: ShieldCheck,
    badge: 'Admin',
  },
];

export function AnalyticsTabs() {
  const location = useLocation();
  const searchParams = new URLSearchParams(location.search);
  const currentTab = searchParams.get('tab') || 'overview';

  return (
    <div className="bg-white dark:bg-neutral-900 border-b border-slate-200 dark:border-neutral-800 px-4 sm:px-6">
      <nav className="flex space-x-2 sm:space-x-4 overflow-x-auto py-2.5 scrollbar-thin scrollbar-thumb-slate-200 dark:scrollbar-thumb-neutral-800">
        {ANALYTICS_TABS.map((tab) => {
          const isActive = currentTab === tab.id;
          const Icon = tab.icon;

          return (
            <Link
              key={tab.id}
              to={tab.href}
              className={`flex items-center gap-2 px-3.5 py-2 rounded-lg text-sm font-medium whitespace-nowrap transition-all ${
                isActive
                  ? 'bg-orange-50 dark:bg-orange-950/40 text-orange-600 dark:text-orange-400 font-semibold shadow-xs'
                  : 'text-slate-600 dark:text-neutral-300 hover:text-slate-900 dark:hover:text-white hover:bg-slate-100 dark:hover:bg-neutral-800/60'
              }`}
            >
              <Icon className={`w-4 h-4 ${isActive ? 'text-orange-600 dark:text-orange-400' : 'text-slate-400 dark:text-neutral-400'}`} />
              <span>{tab.label}</span>
              {tab.badge && (
                <span
                  className={`text-[10px] px-1.5 py-0.5 rounded-full font-bold uppercase tracking-wider ${
                    tab.badge === 'Live'
                      ? 'bg-emerald-100 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-400'
                      : tab.badge === 'AI'
                      ? 'bg-purple-100 dark:bg-purple-950/60 text-purple-700 dark:text-purple-400'
                      : 'bg-slate-200 dark:bg-neutral-800 text-slate-700 dark:text-neutral-300'
                  }`}
                >
                  {tab.badge}
                </span>
              )}
            </Link>
          );
        })}
      </nav>
    </div>
  );
}
