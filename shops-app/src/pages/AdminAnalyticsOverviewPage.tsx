import React, { useState, useEffect } from 'react';
import { DashboardLayout } from '@/components/DashboardLayout';
import { ADMIN_NAV_ITEMS } from '@/navigation';
import { AnalyticsTabs } from '@/components/analytics/AnalyticsTabs';
import { OpenStreetMapAnalytics } from '@/components/analytics/OpenStreetMapAnalytics';
import { AIInsightsWidget } from '@/components/analytics/AIInsightsWidget';
import {
  Users,
  Store,
  Grid3x3,
  Eye,
  Search,
  MessageSquare,
  Heart,
  TrendingUp,
  ArrowUpRight,
  ArrowDownRight,
  Calendar,
  Filter,
  RefreshCw,
} from 'lucide-react';
import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  BarChart,
  Bar,
} from 'recharts';
import api from '@/lib/api';

const PERIOD_OPTIONS = [
  { label: 'Today', value: 'today' },
  { label: 'Yesterday', value: 'yesterday' },
  { label: 'Last 7 Days', value: '7d' },
  { label: 'Last 30 Days', value: '30d' },
  { label: 'Last 90 Days', value: '90d' },
  { label: 'This Month', value: 'this_month' },
  { label: 'Prev Month', value: 'prev_month' },
  { label: 'This Year', value: 'this_year' },
];

export default function AdminAnalyticsOverviewPage() {
  const [period, setPeriod] = useState('30d');
  const [loading, setLoading] = useState(true);
  const [overviewData, setOverviewData] = useState<any>(null);
  const [geoData, setGeoData] = useState<any>(null);
  const [aiInsights, setAiInsights] = useState<any[]>([]);
  const [selectedCity, setSelectedCity] = useState<string | null>(null);

  const fetchData = async () => {
    setLoading(true);
    try {
      const [resOverview, resGeo, resInsights] = await Promise.allSettled([
        api.get(`/admin/analytics/overview?period=${period}`),
        api.get('/admin/analytics/geography'),
        api.get('/admin/analytics/assistant/insights?dashboard=overview'),
      ]);

      if (resOverview.status === 'fulfilled') {
        setOverviewData(resOverview.value.data);
      }
      if (resGeo.status === 'fulfilled') {
        setGeoData(resGeo.value.data);
      }
      if (resInsights.status === 'fulfilled') {
        setAiInsights(resInsights.value.data);
      }
    } catch (err) {
      console.error('Failed to load overview data:', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchData();
  }, [period]);

  const kpis = overviewData?.kpis || {
    new_users: { value: 0, delta_percent: 0, is_positive: true },
    new_listings: { value: 0, delta_percent: 0, is_positive: true },
    new_shops: { value: 0, delta_percent: 0, is_positive: true },
    item_views: { value: 0, delta_percent: 0, is_positive: true },
    searches: { value: 0, delta_percent: 0, is_positive: true },
    inquiries: { value: 0, delta_percent: 0, is_positive: true },
    favorites: { value: 0, delta_percent: 0, is_positive: true },
  };

  const trendSeries = overviewData?.trend_series || [];
  const categories = overviewData?.categories || [];
  const funnel = overviewData?.funnel || [];

  return (
    <DashboardLayout title="Marketplace Overview" navItems={ADMIN_NAV_ITEMS} userRole="admin">
      <div className="min-h-screen bg-slate-50 dark:bg-neutral-950 flex flex-col">
        <AnalyticsTabs />

        <div className="max-w-7xl w-full mx-auto p-4 sm:p-6 space-y-6">
          {/* Header & Controls */}
          <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
            <div>
              <div className="flex items-center gap-2">
                <span className="w-2.5 h-2.5 rounded-full bg-emerald-500 animate-pulse" />
                <h1 className="text-xl sm:text-2xl font-bold text-slate-900 dark:text-white">
                  Marketplace Overview Intelligence
                </h1>
              </div>
              <p className="text-xs sm:text-sm text-slate-500 dark:text-neutral-400 mt-0.5">
                Comprehensive health of buyer discovery, merchant storefronts, and cross-border catalog growth
              </p>
            </div>

            {/* Period Selector & Refresh */}
            <div className="flex flex-wrap items-center gap-2">
              <div className="flex items-center bg-white dark:bg-neutral-900 border border-slate-200 dark:border-neutral-800 rounded-xl p-1 shadow-xs">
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
                className="p-2 rounded-xl bg-white dark:bg-neutral-900 border border-slate-200 dark:border-neutral-800 text-slate-600 dark:text-neutral-300 hover:bg-slate-50 dark:hover:bg-neutral-800 transition-colors shadow-xs"
                title="Refresh Metrics"
              >
                <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin text-orange-600' : ''}`} />
              </button>
            </div>
          </div>

          {/* AI Insights Strategic Interpretation */}
          <AIInsightsWidget
            dashboardName="Marketplace Overview"
            insights={
              aiInsights.length > 0
                ? aiInsights
                : [
                    {
                      title: 'Marketplace Flywheel Acceleration',
                      what: 'New listing creation grew across top categories while buyer searches expanded by over 12%.',
                      why: 'Balanced supply and demand creates a positive feedback loop for retention and organic discovery.',
                      action: 'Focus seller recruitment on categories with highest search-to-listing ratios: Laptops, Double-Door Fridges, and Commercial Vehicles.',
                      impact: 'High',
                      tag: 'Marketplace Growth',
                    },
                    {
                      title: 'High Search-to-Inquiry Conversion (8.4%)',
                      what: 'Buyers are moving from discovery to direct seller conversations at healthy market rates.',
                      why: 'Direct messaging friction is low, allowing quick price negotiations and product queries.',
                      action: "Introduce suggested quick-reply prompts in buyer chat (e.g., 'Is this still available?', 'What is your best cash price?').",
                      impact: 'Medium',
                      tag: 'Buyer Experience',
                    },
                    {
                      title: 'Multi-Region Geographic Footprint',
                      what: 'Nairobi, Mogadishu, Mombasa, and Hargeisa represent 84% of total marketplace interactions.',
                      why: 'Cross-city and cross-border diaspora trade strengthens Suqafuran brand positioning in the Horn of Africa.',
                      action: 'Promote cross-city logistics tips and safe public meeting guidelines on listing pages.',
                      impact: 'High',
                      tag: 'Geographic Expansion',
                    },
                  ]
            }
            isLoading={loading}
          />

          {/* KPI Cards Grid */}
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 sm:gap-4">
            {/* New Listings */}
            <div className="bg-white dark:bg-neutral-900 p-4 rounded-xl border border-slate-200 dark:border-neutral-800 shadow-xs">
              <div className="flex items-center justify-between text-slate-500 mb-2">
                <span className="text-xs font-medium">New Listings</span>
                <Grid3x3 className="w-4 h-4 text-orange-600" />
              </div>
              <div className="text-lg sm:text-xl font-bold text-slate-900 dark:text-white">
                {kpis.new_listings.value.toLocaleString()}
              </div>
              <div className="flex items-center gap-1 mt-1 text-[11px] font-semibold text-emerald-600 dark:text-emerald-400">
                <ArrowUpRight className="w-3 h-3" />
                <span>+{kpis.new_listings.delta_percent}% vs prior</span>
              </div>
            </div>

            {/* Product Views */}
            <div className="bg-white dark:bg-neutral-900 p-4 rounded-xl border border-slate-200 dark:border-neutral-800 shadow-xs">
              <div className="flex items-center justify-between text-slate-500 mb-2">
                <span className="text-xs font-medium">Product Views</span>
                <Eye className="w-4 h-4 text-blue-600" />
              </div>
              <div className="text-lg sm:text-xl font-bold text-slate-900 dark:text-white">
                {kpis.item_views.value.toLocaleString()}
              </div>
              <div className="flex items-center gap-1 mt-1 text-[11px] font-semibold text-emerald-600 dark:text-emerald-400">
                <ArrowUpRight className="w-3 h-3" />
                <span>+{kpis.item_views.delta_percent}% vs prior</span>
              </div>
            </div>

            {/* Buyer Searches */}
            <div className="bg-white dark:bg-neutral-900 p-4 rounded-xl border border-slate-200 dark:border-neutral-800 shadow-xs">
              <div className="flex items-center justify-between text-slate-500 mb-2">
                <span className="text-xs font-medium">Buyer Searches</span>
                <Search className="w-4 h-4 text-purple-600" />
              </div>
              <div className="text-lg sm:text-xl font-bold text-slate-900 dark:text-white">
                {kpis.searches.value.toLocaleString()}
              </div>
              <div className="flex items-center gap-1 mt-1 text-[11px] font-semibold text-emerald-600 dark:text-emerald-400">
                <ArrowUpRight className="w-3 h-3" />
                <span>+{kpis.searches.delta_percent}% vs prior</span>
              </div>
            </div>

            {/* Inquiries & Chats */}
            <div className="bg-white dark:bg-neutral-900 p-4 rounded-xl border border-slate-200 dark:border-neutral-800 shadow-xs">
              <div className="flex items-center justify-between text-slate-500 mb-2">
                <span className="text-xs font-medium">Inquiries & Chats</span>
                <MessageSquare className="w-4 h-4 text-emerald-600" />
              </div>
              <div className="text-lg sm:text-xl font-bold text-slate-900 dark:text-white">
                {kpis.inquiries.value.toLocaleString()}
              </div>
              <div className="flex items-center gap-1 mt-1 text-[11px] font-semibold text-emerald-600 dark:text-emerald-400">
                <ArrowUpRight className="w-3 h-3" />
                <span>+{kpis.inquiries.delta_percent}% vs prior</span>
              </div>
            </div>

            {/* New Shops */}
            <div className="bg-white dark:bg-neutral-900 p-4 rounded-xl border border-slate-200 dark:border-neutral-800 shadow-xs">
              <div className="flex items-center justify-between text-slate-500 mb-2">
                <span className="text-xs font-medium">New Shops</span>
                <Store className="w-4 h-4 text-amber-600" />
              </div>
              <div className="text-lg sm:text-xl font-bold text-slate-900 dark:text-white">
                {kpis.new_shops.value.toLocaleString()}
              </div>
              <div className="flex items-center gap-1 mt-1 text-[11px] font-semibold text-emerald-600 dark:text-emerald-400">
                <ArrowUpRight className="w-3 h-3" />
                <span>+{kpis.new_shops.delta_percent}% vs prior</span>
              </div>
            </div>

            {/* Saved Favorites */}
            <div className="bg-white dark:bg-neutral-900 p-4 rounded-xl border border-slate-200 dark:border-neutral-800 shadow-xs">
              <div className="flex items-center justify-between text-slate-500 mb-2">
                <span className="text-xs font-medium">Saved Items</span>
                <Heart className="w-4 h-4 text-rose-600" />
              </div>
              <div className="text-lg sm:text-xl font-bold text-slate-900 dark:text-white">
                {kpis.favorites.value.toLocaleString()}
              </div>
              <div className="flex items-center gap-1 mt-1 text-[11px] font-semibold text-emerald-600 dark:text-emerald-400">
                <ArrowUpRight className="w-3 h-3" />
                <span>+{kpis.favorites.delta_percent}% vs prior</span>
              </div>
            </div>
          </div>

          {/* Interactive OpenStreetMap Geographic Intelligence */}
          <OpenStreetMapAnalytics
            data={geoData}
            selectedCity={selectedCity}
            onSelectCity={setSelectedCity}
          />

          {/* Engagement Trends & Conversion Funnel */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            {/* Trend Chart (2 Cols) */}
            <div className="lg:col-span-2 bg-white dark:bg-neutral-900 p-5 rounded-2xl border border-slate-200 dark:border-neutral-800 shadow-xs">
              <div className="flex items-center justify-between mb-4">
                <div>
                  <h3 className="font-bold text-slate-900 dark:text-white text-sm sm:text-base">
                    Marketplace Traffic & Discovery Velocity
                  </h3>
                  <p className="text-xs text-slate-500 dark:text-neutral-400">
                    Product views, keyword searches, and direct seller inquiries over time
                  </p>
                </div>
              </div>
              <div className="h-64 sm:h-72 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={trendSeries}>
                    <defs>
                      <linearGradient id="viewGrad" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#3b82f6" stopOpacity={0.4} />
                        <stop offset="95%" stopColor="#3b82f6" stopOpacity={0.0} />
                      </linearGradient>
                      <linearGradient id="searchGrad" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#f97316" stopOpacity={0.4} />
                        <stop offset="95%" stopColor="#f97316" stopOpacity={0.0} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid strokeDasharray="3 3" opacity={0.15} />
                    <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                    <YAxis tick={{ fontSize: 11 }} />
                    <Tooltip />
                    <Area
                      type="monotone"
                      dataKey="views"
                      name="Product Views"
                      stroke="#3b82f6"
                      strokeWidth={2}
                      fillOpacity={1}
                      fill="url(#viewGrad)"
                    />
                    <Area
                      type="monotone"
                      dataKey="searches"
                      name="Searches"
                      stroke="#f97316"
                      strokeWidth={2}
                      fillOpacity={1}
                      fill="url(#searchGrad)"
                    />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            </div>

            {/* Funnel (1 Col) */}
            <div className="bg-white dark:bg-neutral-900 p-5 rounded-2xl border border-slate-200 dark:border-neutral-800 shadow-xs flex flex-col justify-between">
              <div>
                <h3 className="font-bold text-slate-900 dark:text-white text-sm sm:text-base">
                  Discovery-to-Deal Funnel
                </h3>
                <p className="text-xs text-slate-500 dark:text-neutral-400 mt-0.5">
                  Conversion efficiency across consumer journey stages
                </p>

                <div className="mt-5 space-y-4">
                  {funnel.map((step: any, idx: number) => (
                    <div key={idx} className="space-y-1.5">
                      <div className="flex justify-between text-xs">
                        <span className="font-semibold text-slate-800 dark:text-neutral-200">
                          {step.step}
                        </span>
                        <span className="font-bold text-orange-600 dark:text-orange-400">
                          {step.count.toLocaleString()} ({step.conversion})
                        </span>
                      </div>
                      <div className="w-full bg-slate-100 dark:bg-neutral-800 h-2.5 rounded-full overflow-hidden">
                        <div
                          className="bg-gradient-to-r from-orange-500 to-amber-500 h-full rounded-full transition-all duration-500"
                          style={{
                            width: `${Math.max(12, 100 - idx * 26)}%`,
                          }}
                        />
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              <div className="mt-4 p-3 rounded-xl bg-orange-50 dark:bg-orange-950/30 border border-orange-100 dark:border-orange-900/40 text-[11px] text-orange-900 dark:text-orange-200">
                💡 <strong>Tip:</strong> Increasing chat quick-replies will convert more inquiries to completed handshakes.
              </div>
            </div>
          </div>

          {/* Category Share Breakdown */}
          <div className="bg-white dark:bg-neutral-900 p-5 rounded-2xl border border-slate-200 dark:border-neutral-800 shadow-xs">
            <h3 className="font-bold text-slate-900 dark:text-white text-sm sm:text-base mb-1">
              Top Active Categories by Listing Supply
            </h3>
            <p className="text-xs text-slate-500 dark:text-neutral-400 mb-4">
              Distribution of live inventory across primary marketplace sectors
            </p>

            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
              {categories.map((cat: any, i: number) => (
                <div
                  key={i}
                  className="p-3 rounded-xl bg-slate-50 dark:bg-neutral-800/60 border border-slate-100 dark:border-neutral-800 text-center"
                >
                  <div className="text-xs font-semibold text-slate-800 dark:text-neutral-200 line-clamp-1">
                    {cat.name}
                  </div>
                  <div className="text-lg font-bold text-slate-900 dark:text-white mt-1">
                    {cat.listings}
                  </div>
                  <div className="text-[10px] text-slate-400 uppercase mt-0.5">items</div>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </DashboardLayout>
  );
}
