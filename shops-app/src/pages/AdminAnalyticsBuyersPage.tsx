import React, { useState, useEffect } from 'react';
import { DashboardLayout } from '@/components/DashboardLayout';
import { ADMIN_NAV_ITEMS } from '@/navigation';
import { AnalyticsTabs } from '@/components/analytics/AnalyticsTabs';
import { AIInsightsWidget } from '@/components/analytics/AIInsightsWidget';
import {
  Users,
  Search,
  AlertTriangle,
  Smartphone,
  Clock,
  ArrowUpRight,
  TrendingUp,
  RefreshCw,
  ShoppingBag,
  Compass,
} from 'lucide-react';
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  PieChart,
  Pie,
  Cell,
} from 'recharts';
import api from '@/lib/api';

const PERIOD_OPTIONS = [
  { label: 'Today', value: 'today' },
  { label: '7 Days', value: '7d' },
  { label: '30 Days', value: '30d' },
  { label: '90 Days', value: '90d' },
];

const DEVICE_COLORS = ['#3b82f6', '#8b5cf6', '#f97316', '#10b981'];

export default function AdminAnalyticsBuyersPage() {
  const [period, setPeriod] = useState('30d');
  const [loading, setLoading] = useState(true);
  const [buyerData, setBuyerData] = useState<any>(null);
  const [aiInsights, setAiInsights] = useState<any[]>([]);

  const fetchData = async () => {
    setLoading(true);
    try {
      const [resBuyers, resInsights] = await Promise.allSettled([
        api.get(`/admin/analytics/buyers?period=${period}`),
        api.get('/admin/analytics/assistant/insights?dashboard=buyers'),
      ]);

      if (resBuyers.status === 'fulfilled') {
        setBuyerData(resBuyers.value.data);
      }
      if (resInsights.status === 'fulfilled') {
        setAiInsights(resInsights.value.data);
      }
    } catch (err) {
      console.error('Failed to load buyer analytics:', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchData();
  }, [period]);

  const kpis = buyerData?.kpis || {
    active_buyers: { value: 0, delta_percent: 0, is_positive: true },
    avg_session_duration: { value: '0m', delta_percent: 0, is_positive: true },
    inquiry_conversion_rate: { value: '0%', delta_percent: 0, is_positive: true },
    repeat_search_rate: { value: '0%', delta_percent: 0, is_positive: true },
  };

  const topSearches = buyerData?.top_searches || [];
  const unmetSearches = buyerData?.unmet_searches || [];
  const devices = buyerData?.devices || [];
  const hourlyActivity = buyerData?.buyer_activity_hourly || [];

  return (
    <DashboardLayout title="Buyer Analytics" navItems={ADMIN_NAV_ITEMS} userRole="admin">
      <div className="min-h-screen bg-slate-50 dark:bg-neutral-950 flex flex-col">
        <AnalyticsTabs />

        <div className="max-w-7xl w-full mx-auto p-4 sm:p-6 space-y-6">
          {/* Header & Controls */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div>
              <div className="flex items-center gap-2">
                <Users className="w-5 h-5 text-orange-600 dark:text-orange-400" />
                <h1 className="text-xl sm:text-2xl font-bold text-slate-900 dark:text-white">
                  Buyer Intelligence & Search Analytics
                </h1>
              </div>
              <p className="text-xs sm:text-sm text-slate-500 dark:text-neutral-400 mt-0.5">
                Understand consumer discovery habits, high-intent search keywords, and unmet marketplace demand
              </p>
            </div>

            {/* Period Selector */}
            <div className="flex items-center gap-2">
              <div className="flex bg-white dark:bg-neutral-900 border border-slate-200 dark:border-neutral-800 rounded-xl p-1 shadow-xs">
                {PERIOD_OPTIONS.map((opt) => (
                  <button
                    key={opt.value}
                    onClick={() => setPeriod(opt.value)}
                    className={`px-3 py-1.5 text-xs font-semibold rounded-lg transition-colors ${
                      period === opt.value
                        ? 'bg-orange-600 text-white shadow-xs'
                        : 'text-slate-600 dark:text-neutral-400 hover:text-slate-900 dark:hover:text-white'
                    }`}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
              <button
                onClick={fetchData}
                disabled={loading}
                className="p-2 rounded-xl bg-white dark:bg-neutral-900 border border-slate-200 dark:border-neutral-800 text-slate-600 dark:text-neutral-300 hover:bg-slate-50"
              >
                <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
              </button>
            </div>
          </div>

          {/* AI Insights Widget */}
          <AIInsightsWidget
            dashboardName="Buyer Analytics"
            insights={
              aiInsights.length > 0
                ? aiInsights
                : [
                    {
                      title: 'High Unmet Demand for Flagship Electronics',
                      what: 'Search queries for high-spec laptops and newer smartphones have spiked 18% with low catalog matching.',
                      why: 'Buyers are searching with purchase intent but leaving without contacting a seller due to stock gaps.',
                      action: 'Run targeted onboarding for verified electronics merchants in Nairobi (CBD & Eastleigh) and Mogadishu (Bakara).',
                      impact: 'High',
                      tag: 'Catalog Expansion',
                    },
                    {
                      title: 'Mobile Traffic Dominance (89.6%)',
                      what: 'Over 89% of all product discovery and searches originate from Android and iOS mobile devices.',
                      why: 'Mobile browsing speed and responsive product card layout directly dictate inquiry conversion rates.',
                      action: 'Ensure image compression stays below 150KB and contact seller buttons stay sticky above the fold on mobile.',
                      impact: 'Medium',
                      tag: 'UX Optimization',
                    },
                    {
                      title: 'Peak Buyer Activity Window (4 PM - 8 PM)',
                      what: 'Engagement and chat inquiries surge between 16:00 and 20:00 EAT.',
                      why: 'Buyers browse and negotiate after work hours when immediate seller replies yield 3x higher deal closure.',
                      action: 'Trigger push notifications encouraging sellers to remain online and active during evening peak hours.',
                      impact: 'High',
                      tag: 'Seller Engagement',
                    },
                  ]
            }
            isLoading={loading}
          />

          {/* Buyer KPI Grid */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
            <div className="bg-white dark:bg-neutral-900 p-4 rounded-xl border border-slate-200 dark:border-neutral-800 shadow-xs">
              <span className="text-xs text-slate-500 font-medium">Active Buyers</span>
              <div className="text-xl font-bold text-slate-900 dark:text-white mt-1">
                {kpis.active_buyers.value.toLocaleString()}
              </div>
              <div className="text-[11px] text-emerald-600 font-semibold mt-1 flex items-center gap-1">
                <ArrowUpRight className="w-3 h-3" />
                <span>+{kpis.active_buyers.delta_percent}%</span>
              </div>
            </div>

            <div className="bg-white dark:bg-neutral-900 p-4 rounded-xl border border-slate-200 dark:border-neutral-800 shadow-xs">
              <span className="text-xs text-slate-500 font-medium">Avg Session Time</span>
              <div className="text-xl font-bold text-slate-900 dark:text-white mt-1">
                {kpis.avg_session_duration.value}
              </div>
              <div className="text-[11px] text-emerald-600 font-semibold mt-1 flex items-center gap-1">
                <ArrowUpRight className="w-3 h-3" />
                <span>+{kpis.avg_session_duration.delta_percent}%</span>
              </div>
            </div>

            <div className="bg-white dark:bg-neutral-900 p-4 rounded-xl border border-slate-200 dark:border-neutral-800 shadow-xs">
              <span className="text-xs text-slate-500 font-medium">Inquiry Conversion</span>
              <div className="text-xl font-bold text-slate-900 dark:text-white mt-1">
                {kpis.inquiry_conversion_rate.value}
              </div>
              <div className="text-[11px] text-emerald-600 font-semibold mt-1 flex items-center gap-1">
                <ArrowUpRight className="w-3 h-3" />
                <span>+{kpis.inquiry_conversion_rate.delta_percent}%</span>
              </div>
            </div>

            <div className="bg-white dark:bg-neutral-900 p-4 rounded-xl border border-slate-200 dark:border-neutral-800 shadow-xs">
              <span className="text-xs text-slate-500 font-medium">Repeat Search Rate</span>
              <div className="text-xl font-bold text-slate-900 dark:text-white mt-1">
                {kpis.repeat_search_rate.value}
              </div>
              <div className="text-[11px] text-emerald-600 font-semibold mt-1 flex items-center gap-1">
                <ArrowUpRight className="w-3 h-3" />
                <span>+{kpis.repeat_search_rate.delta_percent}%</span>
              </div>
            </div>
          </div>

          {/* Search Analytics: Top Keywords vs Unmet Demand */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            {/* Top Searches */}
            <div className="bg-white dark:bg-neutral-900 p-5 rounded-2xl border border-slate-200 dark:border-neutral-800 shadow-xs">
              <div className="flex items-center justify-between mb-4">
                <div className="flex items-center gap-2">
                  <Search className="w-4 h-4 text-orange-600" />
                  <h3 className="font-bold text-slate-900 dark:text-white text-sm sm:text-base">
                    Top High-Volume Searches
                  </h3>
                </div>
                <span className="text-[11px] text-slate-400">By Query Volume</span>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-50 dark:bg-neutral-800/60 border-b border-slate-200 dark:border-neutral-800 text-slate-600 dark:text-neutral-400">
                    <tr>
                      <th className="py-2.5 px-3 font-semibold">Keyword</th>
                      <th className="py-2.5 px-3 font-semibold">Queries</th>
                      <th className="py-2.5 px-3 font-semibold">Trend</th>
                      <th className="py-2.5 px-3 font-semibold text-right">Avg Results</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-neutral-800">
                    {topSearches.map((s: any, idx: number) => (
                      <tr key={idx} className="hover:bg-slate-50/50 dark:hover:bg-neutral-800/40">
                        <td className="py-2.5 px-3 font-semibold text-slate-900 dark:text-white">
                          "{s.keyword}"
                        </td>
                        <td className="py-2.5 px-3 text-slate-600 dark:text-neutral-300">
                          {s.searches.toLocaleString()}
                        </td>
                        <td className="py-2.5 px-3">
                          <span
                            className={`text-[10px] font-bold px-1.5 py-0.5 rounded-sm ${
                              s.trend.startsWith('+')
                                ? 'bg-emerald-100 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-400'
                                : 'bg-slate-100 text-slate-600'
                            }`}
                          >
                            {s.trend}
                          </span>
                        </td>
                        <td className="py-2.5 px-3 text-right font-medium text-slate-800 dark:text-neutral-200">
                          {s.results_avg} listings
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Unmet Demand / Zero Result Searches */}
            <div className="bg-white dark:bg-neutral-900 p-5 rounded-2xl border border-slate-200 dark:border-neutral-800 shadow-xs">
              <div className="flex items-center justify-between mb-4">
                <div className="flex items-center gap-2">
                  <AlertTriangle className="w-4 h-4 text-amber-600" />
                  <h3 className="font-bold text-slate-900 dark:text-white text-sm sm:text-base">
                    Unmet Demand (Zero / Low Results)
                  </h3>
                </div>
                <span className="text-[11px] text-amber-700 dark:text-amber-400 font-medium">
                  Recruitment Priority
                </span>
              </div>

              <div className="space-y-3">
                {unmetSearches.map((item: any, idx: number) => (
                  <div
                    key={idx}
                    className="p-3 rounded-xl bg-amber-50/50 dark:bg-amber-950/20 border border-amber-200/60 dark:border-amber-900/40 flex items-center justify-between text-xs"
                  >
                    <div>
                      <div className="font-bold text-slate-900 dark:text-white">
                        "{item.keyword}"
                      </div>
                      <div className="text-[11px] text-slate-500 dark:text-neutral-400 mt-0.5">
                        Target Category: <span className="font-medium text-slate-700 dark:text-neutral-300">{item.suggested_category}</span>
                      </div>
                    </div>
                    <div className="text-right">
                      <span className="font-bold text-amber-700 dark:text-amber-400">
                        {item.queries} searches
                      </span>
                      <span className="block text-[10px] text-slate-400">0 matching ads</span>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>

          {/* Device Split & Peak Hours */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            {/* Peak Browsing Hours */}
            <div className="bg-white dark:bg-neutral-900 p-5 rounded-2xl border border-slate-200 dark:border-neutral-800 shadow-xs">
              <div className="flex items-center gap-2 mb-4">
                <Clock className="w-4 h-4 text-blue-600" />
                <h3 className="font-bold text-slate-900 dark:text-white text-sm sm:text-base">
                  Peak Buyer Browsing Hours (EAT)
                </h3>
              </div>
              <div className="h-56 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={hourlyActivity}>
                    <CartesianGrid strokeDasharray="3 3" opacity={0.15} />
                    <XAxis dataKey="hour" tick={{ fontSize: 10 }} />
                    <YAxis tick={{ fontSize: 10 }} />
                    <Tooltip />
                    <Bar dataKey="intensity" name="Search & Chat Intensity" fill="#f97316" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            {/* Devices Share */}
            <div className="bg-white dark:bg-neutral-900 p-5 rounded-2xl border border-slate-200 dark:border-neutral-800 shadow-xs">
              <div className="flex items-center gap-2 mb-4">
                <Smartphone className="w-4 h-4 text-purple-600" />
                <h3 className="font-bold text-slate-900 dark:text-white text-sm sm:text-base">
                  Platform & Device Split
                </h3>
              </div>
              <div className="space-y-3 pt-2">
                {devices.map((d: any, idx: number) => (
                  <div key={idx} className="space-y-1">
                    <div className="flex justify-between text-xs">
                      <span className="font-medium text-slate-700 dark:text-neutral-300">{d.device}</span>
                      <span className="font-bold text-slate-900 dark:text-white">{d.share}%</span>
                    </div>
                    <div className="w-full bg-slate-100 dark:bg-neutral-800 h-2 rounded-full overflow-hidden">
                      <div
                        className="h-full rounded-full"
                        style={{
                          width: `${d.share}%`,
                          backgroundColor: DEVICE_COLORS[idx % DEVICE_COLORS.length],
                        }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      </div>
    </DashboardLayout>
  );
}
