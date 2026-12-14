import React, { useEffect, useState } from 'react';
import {
  AlertTriangle, CheckCircle2, Clock, DollarSign, MessageSquare,
  Phone, RefreshCw, ShieldAlert, ShieldCheck, TrendingUp, Users, XCircle
} from 'lucide-react';
import {
  attributionService,
  type AdminAttributionDashboardData,
} from '@/services/attributionService';
import { DashboardLayout } from '@/components/DashboardLayout';
import { ADMIN_NAV_ITEMS } from '@/admin-dashboard/navigation';

const CLASSIFICATION_STYLES: Record<string, string> = {
  mutually_confirmed: 'bg-emerald-100 text-emerald-800',
  seller_reported_only: 'bg-sky-100 text-sky-800',
  buyer_reported_only: 'bg-indigo-100 text-indigo-800',
  disputed: 'bg-rose-100 text-rose-800',
  unverified: 'bg-slate-100 text-slate-700',
  cancelled: 'bg-neutral-200 text-neutral-700',
};

export default function AdminAttributionPage() {
  const [days, setDays] = useState(30);
  const [data, setData] = useState<AdminAttributionDashboardData | null>(null);
  const [loading, setLoading] = useState(true);
  const [dispatching, setDispatching] = useState(false);
  const [statusMessage, setStatusMessage] = useState('');

  const loadDashboard = async (windowDays = days) => {
    setLoading(true);
    try {
      const res = await attributionService.getAdminDashboard(windowDays);
      setData(res);
    } catch (err) {
      console.error('Failed to load attribution dashboard:', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadDashboard(days);
  }, [days]);

  const handleDispatchFollowUps = async () => {
    setDispatching(true);
    setStatusMessage('');
    try {
      const res = await attributionService.dispatchFollowUps();
      setStatusMessage(`Dispatched ${res?.dispatched ?? 0} scheduled buyer follow-up notifications.`);
      void loadDashboard(days);
    } catch {
      setStatusMessage('Failed to dispatch follow-up notifications.');
    } finally {
      setDispatching(false);
    }
  };

  const handleReviewAnomaly = async (flagId: number, status: 'dismissed' | 'confirmed_fraud') => {
    try {
      await attributionService.reviewAnomaly(
        flagId,
        status,
        status === 'confirmed_fraud' ? 'Confirmed fraudulent/invalid attribution by admin' : 'Reviewed and dismissed'
      );
      void loadDashboard(days);
    } catch {}
  };

  const m = data?.metrics;

  return (
    <DashboardLayout title="Sales Attribution & Fraud Prevention" navItems={ADMIN_NAV_ITEMS} userRole="admin">
    <div className="w-full max-w-[1440px] mx-auto px-2 sm:px-4 lg:px-6 py-4 space-y-6">
      {/* Header */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl sm:text-3xl font-black text-slate-900 dark:text-white">
            Sales Attribution &amp; Fraud Prevention
          </h1>
          <p className="text-xs sm:text-sm text-slate-500 dark:text-neutral-400 mt-1">
            Off-platform lead tracking, two-sided sale verification, and automated anomaly review.
          </p>
        </div>

        <div className="flex items-center gap-2.5 flex-wrap">
          <select
            value={days}
            onChange={(e) => setDays(Number(e.target.value))}
            className="px-3.5 py-2 rounded-xl border border-slate-200 dark:border-neutral-800 bg-white dark:bg-neutral-900 text-xs font-bold"
          >
            <option value={7}>Last 7 days</option>
            <option value={30}>Last 30 days</option>
            <option value={90}>Last 90 days</option>
          </select>

          <button
            type="button"
            onClick={handleDispatchFollowUps}
            disabled={dispatching}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-sky-600 hover:bg-sky-700 text-white text-xs font-bold transition-colors disabled:opacity-50"
          >
            <Clock className="w-3.5 h-3.5" />
            {dispatching ? 'Dispatching...' : 'Run Follow-up Dispatch'}
          </button>

          <button
            type="button"
            onClick={() => void loadDashboard(days)}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl border border-slate-200 dark:border-neutral-800 bg-white dark:bg-neutral-900 text-xs font-bold text-slate-700 dark:text-neutral-200 hover:bg-slate-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        </div>
      </div>

      {statusMessage && (
        <div className="px-4 py-3 rounded-2xl bg-sky-50 border border-sky-200 text-xs font-semibold text-sky-900">
          {statusMessage}
        </div>
      )}

      {/* Primary KPI Grid */}
      <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-4">
        <div className="p-4 rounded-2xl bg-white dark:bg-neutral-950 border border-slate-200 dark:border-neutral-800 shadow-xs">
          <div className="flex items-center justify-between text-slate-400 mb-1">
            <span className="text-[11px] font-bold uppercase">Unique Leads</span>
            <Users className="w-4 h-4 text-sky-500" />
          </div>
          <p className="text-2xl font-black text-slate-900 dark:text-white">{m?.unique_leads ?? 0}</p>
          <p className="text-[11px] text-slate-500 mt-1">{m?.product_contact_clicks ?? 0} contact clicks</p>
        </div>

        <div className="p-4 rounded-2xl bg-white dark:bg-neutral-950 border border-slate-200 dark:border-neutral-800 shadow-xs">
          <div className="flex items-center justify-between text-slate-400 mb-1">
            <span className="text-[11px] font-bold uppercase">Channel Split</span>
            <MessageSquare className="w-4 h-4 text-indigo-500" />
          </div>
          <p className="text-sm font-black text-slate-900 dark:text-white mt-1">
            Msg: {m?.internal_messages ?? 0}
          </p>
          <p className="text-[11px] text-slate-500 mt-0.5 flex items-center gap-2">
            <span>WA: {m?.whatsapp_clicks ?? 0}</span>
            <span className="inline-flex items-center gap-0.5"><Phone className="w-3 h-3" /> {m?.phone_clicks ?? 0}</span>
          </p>
        </div>

        <div className="p-4 rounded-2xl bg-white dark:bg-neutral-950 border border-emerald-200 dark:border-emerald-900/60 shadow-xs">
          <div className="flex items-center justify-between text-emerald-600 mb-1">
            <span className="text-[11px] font-bold uppercase">Verified Sales</span>
            <ShieldCheck className="w-4 h-4" />
          </div>
          <p className="text-2xl font-black text-emerald-600">{m?.mutually_confirmed_sales ?? 0}</p>
          <p className="text-[11px] text-emerald-700/80 mt-1">Mutually confirmed</p>
        </div>

        <div className="p-4 rounded-2xl bg-white dark:bg-neutral-950 border border-slate-200 dark:border-neutral-800 shadow-xs">
          <div className="flex items-center justify-between text-sky-600 mb-1">
            <span className="text-[11px] font-bold uppercase">Reported Sales</span>
            <TrendingUp className="w-4 h-4" />
          </div>
          <p className="text-2xl font-black text-slate-900 dark:text-white">{m?.seller_reported_sales ?? 0}</p>
          <p className="text-[11px] text-slate-500 mt-1">Buyer reported: {m?.buyer_reported_sales ?? 0}</p>
        </div>

        <div className="p-4 rounded-2xl bg-white dark:bg-neutral-950 border border-rose-200 dark:border-rose-900/60 shadow-xs">
          <div className="flex items-center justify-between text-rose-600 mb-1">
            <span className="text-[11px] font-bold uppercase">Disputed / Unverified</span>
            <AlertTriangle className="w-4 h-4" />
          </div>
          <p className="text-2xl font-black text-rose-600">{m?.disputed_sales ?? 0}</p>
          <p className="text-[11px] text-slate-500 mt-1">Unverified: {m?.unverified_outcomes ?? 0}</p>
        </div>

        <div className="p-4 rounded-2xl bg-white dark:bg-neutral-950 border border-slate-200 dark:border-neutral-800 shadow-xs">
          <div className="flex items-center justify-between text-amber-600 mb-1">
            <span className="text-[11px] font-bold uppercase">Conversion</span>
            <DollarSign className="w-4 h-4" />
          </div>
          <p className="text-lg font-black text-slate-900 dark:text-white">
            {m?.lead_to_confirmed_sale_conversion ?? 0}% <span className="text-xs font-semibold text-emerald-600">verified</span>
          </p>
          <p className="text-[11px] text-slate-500 mt-1">
            {m?.lead_to_reported_sale_conversion ?? 0}% reported · Rate {m?.seller_reporting_rate ?? 0}%
          </p>
        </div>
      </div>

      {/* Verified vs Reported vs Estimated Value Breakdown */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <div className="p-5 rounded-2xl bg-emerald-50/70 dark:bg-emerald-950/20 border border-emerald-200 dark:border-emerald-900/50">
          <p className="text-xs font-bold uppercase text-emerald-700 dark:text-emerald-400">
            Verified Transaction Value (Mutually Confirmed)
          </p>
          <p className="text-2xl font-black text-emerald-900 dark:text-white mt-1">
            KES {(m?.verified_transaction_value ?? 0).toLocaleString()}
          </p>
        </div>
        <div className="p-5 rounded-2xl bg-sky-50/70 dark:bg-sky-950/20 border border-sky-200 dark:border-sky-900/50">
          <p className="text-xs font-bold uppercase text-sky-700 dark:text-sky-400">
            Seller-Reported Transaction Value
          </p>
          <p className="text-2xl font-black text-sky-900 dark:text-white mt-1">
            KES {(m?.reported_transaction_value ?? 0).toLocaleString()}
          </p>
        </div>
        <div className="p-5 rounded-2xl bg-amber-50/70 dark:bg-amber-950/20 border border-amber-200 dark:border-amber-900/50">
          <p className="text-xs font-bold uppercase text-amber-700 dark:text-amber-400">
            Estimated Transaction Value (Weighted)
          </p>
          <p className="text-2xl font-black text-amber-900 dark:text-white mt-1">
            KES {(m?.estimated_transaction_value ?? 0).toLocaleString()}
          </p>
        </div>
      </div>

      {/* Two-column: Anomalies & Recent Attributions */}
      <div className="grid grid-cols-1 xl:grid-cols-5 gap-6">
        {/* Fraud & Anomaly Flags */}
        <div className="xl:col-span-2 rounded-3xl bg-white dark:bg-neutral-950 border border-slate-200 dark:border-neutral-800 p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-black text-slate-900 dark:text-white flex items-center gap-2">
              <ShieldAlert className="w-5 h-5 text-rose-500" />
              Flagged Anomalies for Review
            </h2>
            <span className="text-xs font-bold text-slate-400">
              {data?.anomalies.filter((a) => a.status === 'pending_review').length ?? 0} pending
            </span>
          </div>

          {!data?.anomalies.length ? (
            <p className="text-xs text-slate-500 py-6 text-center">No anomalies flagged in this window.</p>
          ) : (
            <div className="space-y-3 max-h-[460px] overflow-y-auto pr-1">
              {data.anomalies.map((flag) => (
                <div
                  key={flag.id}
                  className="p-3.5 rounded-2xl bg-slate-50 dark:bg-neutral-900 border border-slate-200/80 dark:border-neutral-800 space-y-2"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-black text-slate-900 dark:text-white capitalize">
                      {flag.anomaly_type.replace(/_/g, ' ')}
                    </span>
                    <span
                      className={`px-2 py-0.5 rounded-full text-[10px] font-bold uppercase ${
                        flag.severity === 'high'
                          ? 'bg-rose-100 text-rose-800'
                          : flag.severity === 'medium'
                            ? 'bg-amber-100 text-amber-800'
                            : 'bg-slate-200 text-slate-700'
                      }`}
                    >
                      {flag.severity} · {flag.status.replace('_', ' ')}
                    </span>
                  </div>
                  <p className="text-xs text-slate-600 dark:text-neutral-300 leading-relaxed">
                    {flag.description}
                  </p>
                  {flag.status === 'pending_review' && (
                    <div className="flex gap-2 pt-1">
                      <button
                        type="button"
                        onClick={() => handleReviewAnomaly(flag.id, 'dismissed')}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-white border border-slate-200 text-[11px] font-bold text-slate-700 hover:bg-slate-100"
                      >
                        <CheckCircle2 className="w-3 h-3 text-emerald-600" />
                        Dismiss
                      </button>
                      <button
                        type="button"
                        onClick={() => handleReviewAnomaly(flag.id, 'confirmed_fraud')}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-rose-600 text-[11px] font-bold text-white hover:bg-rose-700"
                      >
                        <XCircle className="w-3 h-3" />
                        Confirm Fraud
                      </button>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Recent Sale Attributions */}
        <div className="xl:col-span-3 rounded-3xl bg-white dark:bg-neutral-950 border border-slate-200 dark:border-neutral-800 p-5 space-y-4 overflow-hidden">
          <h2 className="text-base font-black text-slate-900 dark:text-white">
            Recent Sale Attributions &amp; Classifications
          </h2>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 dark:border-neutral-800 text-[11px] uppercase text-slate-400">
                  <th className="py-2.5 pr-3">ID / Product</th>
                  <th className="py-2.5 pr-3">Seller</th>
                  <th className="py-2.5 pr-3">Origin</th>
                  <th className="py-2.5 pr-3">Reported Price</th>
                  <th className="py-2.5 pr-3">Classification</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-neutral-800/80">
                {!data?.recent_attributions.length ? (
                  <tr>
                    <td colSpan={5} className="py-8 text-center text-slate-400">
                      No attribution records yet.
                    </td>
                  </tr>
                ) : (
                  data.recent_attributions.map((row) => (
                    <tr key={row.id}>
                      <td className="py-3 pr-3">
                        <p className="font-bold text-slate-900 dark:text-white truncate max-w-[200px]">
                          {row.product_title}
                        </p>
                        <p className="text-[10px] text-slate-400 font-mono">{row.attribution_uid}</p>
                      </td>
                      <td className="py-3 pr-3 text-slate-700 dark:text-neutral-300">{row.seller_name}</td>
                      <td className="py-3 pr-3 capitalize text-slate-600 dark:text-neutral-400">{row.origin}</td>
                      <td className="py-3 pr-3 font-semibold text-slate-900 dark:text-white">
                        {row.seller_reported_price != null
                          ? `${row.currency} ${row.seller_reported_price.toLocaleString()}`
                          : '—'}
                      </td>
                      <td className="py-3 pr-3">
                        <span
                          className={`inline-block px-2.5 py-0.5 rounded-full text-[10px] font-bold capitalize ${
                            CLASSIFICATION_STYLES[row.classification] || 'bg-slate-100 text-slate-700'
                          }`}
                        >
                          {row.classification.replace(/_/g, ' ')}
                        </span>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
    </DashboardLayout>
  );
}
