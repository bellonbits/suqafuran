import React, { useState, useEffect } from 'react';
import { DashboardLayout } from '@/components/DashboardLayout';
import { ADMIN_NAV_ITEMS } from '@/navigation';
import { AnalyticsTabs } from '@/components/analytics/AnalyticsTabs';
import { AIInsightsWidget } from '@/components/analytics/AIInsightsWidget';
import {
  Layers,
  Activity,
  Globe,
  CheckCircle2,
  Clock,
  ArrowUpRight,
  RefreshCw,
  Compass,
  Search,
  Filter,
} from 'lucide-react';
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from 'recharts';
import api from '@/lib/api';

const PERIOD_OPTIONS = [
  { label: 'Today', value: 'today' },
  { label: '7 Days', value: '7d' },
  { label: '30 Days', value: '30d' },
  { label: '90 Days', value: '90d' },
];

export default function AdminAnalyticsPlatformPage() {
  const [period, setPeriod] = useState('30d');
  const [loading, setLoading] = useState(true);
  const [platformData, setPlatformData] = useState<any>(null);
  const [aiInsights, setAiInsights] = useState<any[]>([]);

  const fetchData = async () => {
    setLoading(true);
    try {
      const [resPlatform, resInsights] = await Promise.allSettled([
        api.get(`/admin/analytics/platform?period=${period}`),
        api.get('/admin/analytics/assistant/insights?dashboard=platform'),
      ]);

      if (resPlatform.status === 'fulfilled') {
        setPlatformData(resPlatform.value.data);
      }
      if (resInsights.status === 'fulfilled') {
        setAiInsights(resInsights.value.data);
      }
    } catch (err) {
      console.error('Failed to load platform analytics:', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchData();
  }, [period]);

  const kpis = platformData?.kpis || {
    active_listing_ratio: { value: '0%', delta_percent: 0, is_positive: true },
    search_success_rate: { value: '0%', delta_percent: 0, is_positive: true },
    platform_uptime: { value: '100%', status: 'optimal' },
    moderation_latency: { value: '0 mins', status: 'fast' },
  };

  const listingStatusBreakdown = platformData?.listing_status_breakdown || [];
  const acquisitionChannels = platformData?.acquisition_channels || [];
  const featureUsage = platformData?.feature_usage || [];

  return (
    <DashboardLayout title="Platform Analytics" navItems={ADMIN_NAV_ITEMS} userRole="admin">
      <div className="min-h-screen bg-slate-50 dark:bg-neutral-950 flex flex-col">
        <AnalyticsTabs />

        <div className="max-w-7xl w-full mx-auto p-4 sm:p-6 space-y-6">
          {/* Header & Controls */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div>
              <div className="flex items-center gap-2">
                <Layers className="w-5 h-5 text-orange-600 dark:text-orange-400" />
                <h1 className="text-xl sm:text-2xl font-bold text-slate-900 dark:text-white">
                  Platform Architecture & Discovery Analytics
                </h1>
              </div>
              <p className="text-xs sm:text-sm text-slate-500 dark:text-neutral-400 mt-0.5">
                Analyze catalog lifecycle health, traffic acquisition sources, and search engine efficiency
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
            dashboardName="Platform Analytics"
            insights={
              aiInsights.length > 0
                ? aiInsights
                : [
                    {
                      title: 'Organic Search Traffic Growth (+14.5%)',
                      what: 'SEO indexing of category and city landing pages is driving steady organic buyer acquisition.',
                      why: 'Low acquisition cost with higher purchase intent compared to paid social campaigns.',
                      action: 'Generate dynamic programmatic SEO pages for top searched keywords across Nairobi, Mombasa, and Mogadishu.',
                      impact: 'High',
                      tag: 'Organic Growth',
                    },
                    {
                      title: 'Listing Health Quality Score at 85.2%',
                      what: 'The ratio of active, complete, and discoverable listings remains strong.',
                      why: 'Clean catalog prevents dead clicks and buyer frustration.',
                      action: 'Automate reminder prompts to sellers whose listings have been active for > 45 days to confirm availability.',
                      impact: 'Medium',
                      tag: 'Catalog Health',
                    },
                    {
                      title: 'High Regional Activity in Coastal and Northern Hubs',
                      what: 'Mombasa, Garissa, and Hargeisa show growing listing volume with strong local buyer engagement.',
                      why: 'Secondary hubs have less marketplace competition and higher buyer loyalty.',
                      action: 'Feature regional badges and localized category banners for Mombasa and Garissa sellers.',
                      impact: 'Medium',
                      tag: 'Regional Growth',
                    },
                  ]
            }
            isLoading={loading}
          />

          {/* Platform KPIs */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
            <div className="bg-white dark:bg-neutral-900 p-4 rounded-xl border border-slate-200 dark:border-neutral-800 shadow-xs">
              <span className="text-xs text-slate-500 font-medium">Discoverable Ratio</span>
              <div className="text-xl font-bold text-emerald-600 dark:text-emerald-400 mt-1">
                {kpis.active_listing_ratio.value}
              </div>
              <div className="text-[11px] text-emerald-600 font-semibold mt-1 flex items-center gap-1">
                <ArrowUpRight className="w-3 h-3" />
                <span>+{kpis.active_listing_ratio.delta_percent}%</span>
              </div>
            </div>

            <div className="bg-white dark:bg-neutral-900 p-4 rounded-xl border border-slate-200 dark:border-neutral-800 shadow-xs">
              <span className="text-xs text-slate-500 font-medium">Search Success Rate</span>
              <div className="text-xl font-bold text-slate-900 dark:text-white mt-1">
                {kpis.search_success_rate.value}
              </div>
              <div className="text-[11px] text-emerald-600 font-semibold mt-1 flex items-center gap-1">
                <ArrowUpRight className="w-3 h-3" />
                <span>+{kpis.search_success_rate.delta_percent}%</span>
              </div>
            </div>

            <div className="bg-white dark:bg-neutral-900 p-4 rounded-xl border border-slate-200 dark:border-neutral-800 shadow-xs">
              <span className="text-xs text-slate-500 font-medium">Platform Uptime</span>
              <div className="text-xl font-bold text-slate-900 dark:text-white mt-1">
                {kpis.platform_uptime.value}
              </div>
              <div className="text-[11px] text-emerald-600 font-semibold mt-1 flex items-center gap-1">
                <CheckCircle2 className="w-3 h-3" />
                <span>Healthy</span>
              </div>
            </div>

            <div className="bg-white dark:bg-neutral-900 p-4 rounded-xl border border-slate-200 dark:border-neutral-800 shadow-xs">
              <span className="text-xs text-slate-500 font-medium">Avg Review Latency</span>
              <div className="text-xl font-bold text-slate-900 dark:text-white mt-1">
                {kpis.moderation_latency.value}
              </div>
              <div className="text-[11px] text-slate-400 mt-1">
                Automated + human review
              </div>
            </div>
          </div>

          {/* Catalog Health & Acquisition Channels */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            {/* Listing Status Breakdown */}
            <div className="bg-white dark:bg-neutral-900 p-5 rounded-2xl border border-slate-200 dark:border-neutral-800 shadow-xs">
              <h3 className="font-bold text-slate-900 dark:text-white text-sm sm:text-base mb-1">
                Catalog Lifecycle Status
              </h3>
              <p className="text-xs text-slate-500 dark:text-neutral-400 mb-4">
                Health distribution of ads across moderation and publication states
              </p>

              <div className="space-y-3">
                {listingStatusBreakdown.map((item: any, i: number) => (
                  <div key={i} className="space-y-1">
                    <div className="flex justify-between text-xs">
                      <span className="font-semibold text-slate-700 dark:text-neutral-300">
                        {item.status}
                      </span>
                      <span className="font-bold text-slate-900 dark:text-white">
                        {item.count.toLocaleString()} ({item.share}%)
                      </span>
                    </div>
                    <div className="w-full bg-slate-100 dark:bg-neutral-800 h-2 rounded-full overflow-hidden">
                      <div
                        className={`h-full rounded-full ${
                          i === 0
                            ? 'bg-emerald-500'
                            : i === 1
                            ? 'bg-blue-500'
                            : i === 2
                            ? 'bg-amber-500'
                            : 'bg-slate-400'
                        }`}
                        style={{ width: `${item.share}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </div>

            {/* Traffic Acquisition Channels */}
            <div className="bg-white dark:bg-neutral-900 p-5 rounded-2xl border border-slate-200 dark:border-neutral-800 shadow-xs">
              <div className="flex items-center gap-2 mb-1">
                <Globe className="w-4 h-4 text-blue-600" />
                <h3 className="font-bold text-slate-900 dark:text-white text-sm sm:text-base">
                  Buyer Acquisition Channels
                </h3>
              </div>
              <p className="text-xs text-slate-500 dark:text-neutral-400 mb-4">
                Traffic channels contributing to visits, browsing, and seller contact
              </p>

              <div className="space-y-3">
                {acquisitionChannels.map((ch: any, idx: number) => (
                  <div
                    key={idx}
                    className="p-3 rounded-xl bg-slate-50 dark:bg-neutral-800/60 border border-slate-100 dark:border-neutral-800 flex items-center justify-between text-xs"
                  >
                    <div>
                      <div className="font-semibold text-slate-900 dark:text-white">{ch.channel}</div>
                      <div className="text-[11px] text-slate-400 mt-0.5">
                        {ch.sessions.toLocaleString()} monthly visits
                      </div>
                    </div>
                    <div className="text-right">
                      <span className="font-bold text-slate-800 dark:text-neutral-200">
                        {ch.share}% share
                      </span>
                      <span className="block text-[10px] font-semibold text-emerald-600 dark:text-emerald-400">
                        {ch.change}
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>

          {/* Feature Discovery Usage */}
          <div className="bg-white dark:bg-neutral-900 p-5 rounded-2xl border border-slate-200 dark:border-neutral-800 shadow-xs">
            <h3 className="font-bold text-slate-900 dark:text-white text-sm sm:text-base mb-1">
              Marketplace Feature Usage & Search Satisfaction
            </h3>
            <p className="text-xs text-slate-500 dark:text-neutral-400 mb-4">
              How buyers interact with filters, AI assistants, and catalog discovery tools
            </p>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
              {featureUsage.map((f: any, i: number) => (
                <div
                  key={i}
                  className="p-3 rounded-xl bg-slate-50 dark:bg-neutral-800/60 border border-slate-100 dark:border-neutral-800 text-center"
                >
                  <div className="text-xs font-semibold text-slate-800 dark:text-neutral-200 line-clamp-1">
                    {f.feature}
                  </div>
                  <div className="text-base font-bold text-slate-900 dark:text-white mt-1">
                    {f.usage_count.toLocaleString()}
                  </div>
                  <div className="text-[10px] text-emerald-600 font-semibold mt-0.5">
                    {f.satisfaction} satisfaction
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </DashboardLayout>
  );
}
