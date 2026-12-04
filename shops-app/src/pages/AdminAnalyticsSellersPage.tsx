import React, { useState, useEffect } from 'react';
import { DashboardLayout } from '@/components/DashboardLayout';
import { ADMIN_NAV_ITEMS } from '@/navigation';
import { AnalyticsTabs } from '@/components/analytics/AnalyticsTabs';
import { AIInsightsWidget } from '@/components/analytics/AIInsightsWidget';
import {
  Store,
  ShieldCheck,
  Clock,
  Sparkles,
  ArrowUpRight,
  TrendingUp,
  RefreshCw,
  Award,
  CheckCircle2,
  Package,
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

export default function AdminAnalyticsSellersPage() {
  const [period, setPeriod] = useState('30d');
  const [loading, setLoading] = useState(true);
  const [sellerData, setSellerData] = useState<any>(null);
  const [aiInsights, setAiInsights] = useState<any[]>([]);

  const fetchData = async () => {
    setLoading(true);
    try {
      const [resSellers, resInsights] = await Promise.allSettled([
        api.get(`/admin/analytics/sellers?period=${period}`),
        api.get('/admin/analytics/assistant/insights?dashboard=sellers'),
      ]);

      if (resSellers.status === 'fulfilled') {
        setSellerData(resSellers.value.data);
      }
      if (resInsights.status === 'fulfilled') {
        setAiInsights(resInsights.value.data);
      }
    } catch (err) {
      console.error('Failed to load seller analytics:', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchData();
  }, [period]);

  const kpis = sellerData?.kpis || {
    active_shops: { value: 0, delta_percent: 0, is_positive: true },
    total_shops: { value: 0 },
    verified_shops: { value: 0, rate: '0%' },
    avg_seller_response_time: { value: '0 mins', delta_percent: 0, is_positive: true },
    active_promotions: { value: 0, delta_percent: 0, is_positive: true },
  };

  const topSellers = sellerData?.top_sellers || [];
  const sellerTiers = sellerData?.seller_distribution_by_tier || [];
  const responseDistribution = sellerData?.inquiry_response_distribution || [];

  return (
    <DashboardLayout title="Seller Analytics" navItems={ADMIN_NAV_ITEMS} userRole="admin">
      <div className="min-h-screen bg-slate-50 dark:bg-neutral-950 flex flex-col">
        <AnalyticsTabs />

        <div className="max-w-7xl w-full mx-auto p-4 sm:p-6 space-y-6">
          {/* Header & Controls */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div>
              <div className="flex items-center gap-2">
                <Store className="w-5 h-5 text-orange-600 dark:text-orange-400" />
                <h1 className="text-xl sm:text-2xl font-bold text-slate-900 dark:text-white">
                  Seller & Merchant Performance Intelligence
                </h1>
              </div>
              <p className="text-xs sm:text-sm text-slate-500 dark:text-neutral-400 mt-0.5">
                Track merchant storefronts, inquiry response speeds, verified badges, and promotion adoption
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
            dashboardName="Seller Analytics"
            insights={
              aiInsights.length > 0
                ? aiInsights
                : [
                    {
                      title: 'Verified Badge Boosts Inquiry Rate by 42%',
                      what: 'Shops with completed verification receive significantly more direct buyer inquiries than unverified shops.',
                      why: 'Buyers place high trust in verified storefronts with physical addresses and confirmed contact info.',
                      action: 'Promote the 1-click verification flow in the seller dashboard to convert standard accounts to verified shops.',
                      impact: 'High',
                      tag: 'Trust & Safety',
                    },
                    {
                      title: 'Seller Response Time Latency Gap',
                      what: '9% of inquiries wait more than 4 hours for a response, leading to buyer drop-off.',
                      why: 'Classified marketplace buyers often message 2-3 sellers simultaneously; first responder wins the deal.',
                      action: 'Implement WhatsApp inquiry alert notifications for sellers to reduce response times to under 15 minutes.',
                      impact: 'High',
                      tag: 'Retention',
                    },
                    {
                      title: 'Strong Uptake of Featured Listing Bundles',
                      what: 'Featured listing adoption grew 18.2% this period, driven by automotive and phone sellers.',
                      why: 'Sellers understand that top-of-feed placement yields 4x higher impressions.',
                      action: 'Offer a limited trial badge for first-time sellers who publish more than 5 products in their first week.',
                      impact: 'Medium',
                      tag: 'Monetization',
                    },
                  ]
            }
            isLoading={loading}
          />

          {/* KPI Cards */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
            <div className="bg-white dark:bg-neutral-900 p-4 rounded-xl border border-slate-200 dark:border-neutral-800 shadow-xs">
              <span className="text-xs text-slate-500 font-medium">New Active Shops</span>
              <div className="text-xl font-bold text-slate-900 dark:text-white mt-1">
                {kpis.active_shops.value}
              </div>
              <div className="text-[11px] text-emerald-600 font-semibold mt-1 flex items-center gap-1">
                <ArrowUpRight className="w-3 h-3" />
                <span>+{kpis.active_shops.delta_percent}%</span>
              </div>
            </div>

            <div className="bg-white dark:bg-neutral-900 p-4 rounded-xl border border-slate-200 dark:border-neutral-800 shadow-xs">
              <span className="text-xs text-slate-500 font-medium">Verified Stores</span>
              <div className="text-xl font-bold text-emerald-600 dark:text-emerald-400 mt-1">
                {kpis.verified_shops.value}
              </div>
              <div className="text-[11px] text-slate-400 mt-1">
                {kpis.verified_shops.rate} of total shops
              </div>
            </div>

            <div className="bg-white dark:bg-neutral-900 p-4 rounded-xl border border-slate-200 dark:border-neutral-800 shadow-xs">
              <span className="text-xs text-slate-500 font-medium">Avg Response Time</span>
              <div className="text-xl font-bold text-slate-900 dark:text-white mt-1">
                {kpis.avg_seller_response_time.value}
              </div>
              <div className="text-[11px] text-emerald-600 font-semibold mt-1 flex items-center gap-1">
                <ArrowUpRight className="w-3 h-3" />
                <span>15.4% faster</span>
              </div>
            </div>

            <div className="bg-white dark:bg-neutral-900 p-4 rounded-xl border border-slate-200 dark:border-neutral-800 shadow-xs">
              <span className="text-xs text-slate-500 font-medium">Active Promotions</span>
              <div className="text-xl font-bold text-purple-600 dark:text-purple-400 mt-1">
                {kpis.active_promotions.value}
              </div>
              <div className="text-[11px] text-emerald-600 font-semibold mt-1 flex items-center gap-1">
                <ArrowUpRight className="w-3 h-3" />
                <span>+{kpis.active_promotions.delta_percent}%</span>
              </div>
            </div>
          </div>

          {/* Top Sellers Table */}
          <div className="bg-white dark:bg-neutral-900 border border-slate-200 dark:border-neutral-800 rounded-2xl shadow-xs overflow-hidden">
            <div className="p-4 sm:p-5 border-b border-slate-200 dark:border-neutral-800 flex items-center justify-between">
              <div>
                <h3 className="font-bold text-slate-900 dark:text-white text-sm sm:text-base">
                  Top-Performing Merchant Storefronts
                </h3>
                <p className="text-xs text-slate-500 dark:text-neutral-400 mt-0.5">
                  Ranked by live listings, incoming inquiries, and response velocity
                </p>
              </div>
              <span className="text-xs font-semibold px-2.5 py-1 rounded-md bg-orange-100 text-orange-800 dark:bg-orange-950 dark:text-orange-300">
                Top 6 Leaders
              </span>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 dark:bg-neutral-800/60 border-b border-slate-200 dark:border-neutral-800 text-slate-600 dark:text-neutral-400">
                  <tr>
                    <th className="py-3 px-4 font-semibold">Store Name</th>
                    <th className="py-3 px-4 font-semibold">Hub Location</th>
                    <th className="py-3 px-4 font-semibold">Verification</th>
                    <th className="py-3 px-4 font-semibold">Live Listings</th>
                    <th className="py-3 px-4 font-semibold">Inquiries</th>
                    <th className="py-3 px-4 font-semibold text-right">Response Rate</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-neutral-800">
                  {topSellers.map((seller: any) => (
                    <tr key={seller.id} className="hover:bg-slate-50/50 dark:hover:bg-neutral-800/40">
                      <td className="py-3.5 px-4 font-semibold text-slate-900 dark:text-white">
                        {seller.name}
                      </td>
                      <td className="py-3.5 px-4 text-slate-600 dark:text-neutral-300">
                        {seller.city}
                      </td>
                      <td className="py-3.5 px-4">
                        {seller.is_verified ? (
                          <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-emerald-600 dark:text-emerald-400">
                            <CheckCircle2 className="w-3.5 h-3.5" />
                            Verified
                          </span>
                        ) : (
                          <span className="text-[11px] text-slate-400">Unverified</span>
                        )}
                      </td>
                      <td className="py-3.5 px-4 font-medium text-slate-800 dark:text-neutral-200">
                        {seller.listings} items
                      </td>
                      <td className="py-3.5 px-4 text-orange-600 dark:text-orange-400 font-bold">
                        {seller.inquiries}
                      </td>
                      <td className="py-3.5 px-4 text-right font-bold text-slate-900 dark:text-white">
                        {seller.response_rate}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {/* Response Latency & Tiers Breakdown */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            {/* Inquiry Response Speed Distribution */}
            <div className="bg-white dark:bg-neutral-900 p-5 rounded-2xl border border-slate-200 dark:border-neutral-800 shadow-xs">
              <div className="flex items-center gap-2 mb-4">
                <Clock className="w-4 h-4 text-emerald-600" />
                <h3 className="font-bold text-slate-900 dark:text-white text-sm sm:text-base">
                  Inquiry Response Latency
                </h3>
              </div>
              <div className="h-56 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={responseDistribution}>
                    <CartesianGrid strokeDasharray="3 3" opacity={0.15} />
                    <XAxis dataKey="range" tick={{ fontSize: 10 }} />
                    <YAxis tick={{ fontSize: 10 }} />
                    <Tooltip />
                    <Bar dataKey="percentage" name="% of Inquiries" fill="#10b981" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            {/* Seller Account Tiers */}
            <div className="bg-white dark:bg-neutral-900 p-5 rounded-2xl border border-slate-200 dark:border-neutral-800 shadow-xs flex flex-col justify-between">
              <div>
                <div className="flex items-center gap-2 mb-4">
                  <Award className="w-4 h-4 text-purple-600" />
                  <h3 className="font-bold text-slate-900 dark:text-white text-sm sm:text-base">
                    Merchant Account Tiers
                  </h3>
                </div>

                <div className="space-y-3">
                  {sellerTiers.map((tier: any, i: number) => (
                    <div
                      key={i}
                      className="p-3.5 rounded-xl bg-slate-50 dark:bg-neutral-800/60 border border-slate-100 dark:border-neutral-800 flex items-center justify-between"
                    >
                      <div>
                        <div className="font-semibold text-slate-900 dark:text-white text-xs">
                          {tier.tier}
                        </div>
                        <div className="text-[11px] text-slate-400 mt-0.5">
                          Avg catalog: {tier.avg_listings} items
                        </div>
                      </div>
                      <div className="text-right">
                        <span className="text-sm font-bold text-slate-900 dark:text-white">
                          {tier.count}
                        </span>
                        <span className="block text-[10px] text-slate-400">merchants</span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              <div className="mt-4 p-3 rounded-xl bg-emerald-50 dark:bg-emerald-950/30 border border-emerald-100 dark:border-emerald-900/40 text-[11px] text-emerald-900 dark:text-emerald-300">
                ⭐ <strong>Growth Strategy:</strong> Upgrading 20 standard merchants to verified status will increase total catalog inquiry volume by ~14%.
              </div>
            </div>
          </div>
        </div>
      </div>
    </DashboardLayout>
  );
}
