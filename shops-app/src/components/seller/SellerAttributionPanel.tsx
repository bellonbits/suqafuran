import React, { useEffect, useState } from 'react';
import { Award, CheckCircle2, DollarSign, ShieldCheck, Sparkles, TrendingUp, X } from 'lucide-react';
import {
  attributionService,
  type SellerAttributionInsights,
  type SellerLeadItem,
} from '@/services/attributionService';

export const SellerAttributionInsightsCard: React.FC<{ onOpenReportModal?: () => void }> = ({
  onOpenReportModal,
}) => {
  const [insights, setInsights] = useState<SellerAttributionInsights | null>(null);

  useEffect(() => {
    attributionService
      .getSellerInsights()
      .then(setInsights)
      .catch(() => {});
  }, []);

  if (!insights) return null;

  return (
    <div className="rounded-3xl border border-sky-200/80 dark:border-neutral-800 bg-gradient-to-br from-sky-50/70 via-white to-amber-50/40 dark:from-neutral-900 dark:via-neutral-950 dark:to-neutral-900 p-5 sm:p-6 shadow-xs space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-2xl bg-sky-500 text-white flex items-center justify-center shrink-0">
            <Award className="w-5 h-5" />
          </div>
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <h3 className="text-sm sm:text-base font-black text-slate-900 dark:text-white">
                Seller Performance &amp; Attribution Insights
              </h3>
              <span className="px-2.5 py-0.5 rounded-full text-[10px] font-bold bg-emerald-100 text-emerald-800">
                {insights.reliability_tier}
              </span>
              {insights.promo_eligible && (
                <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[10px] font-bold bg-amber-100 text-amber-800">
                  <Sparkles className="w-3 h-3" />
                  Promo Eligible
                </span>
              )}
            </div>
            <p className="text-xs text-slate-500 dark:text-neutral-400">
              Honest reporting unlocks verified transaction recognition and promotional boosts.
            </p>
          </div>
        </div>

        {onOpenReportModal && (
          <button
            type="button"
            onClick={onOpenReportModal}
            className="px-4 py-2 rounded-xl bg-orange-500 hover:bg-orange-600 text-white text-xs font-bold shadow-xs transition-colors shrink-0"
          >
            Report a Sale
          </button>
        )}
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <div className="p-3.5 rounded-2xl bg-white dark:bg-neutral-900 border border-slate-100 dark:border-neutral-800">
          <p className="text-[11px] font-semibold text-slate-500 uppercase">Total Leads</p>
          <p className="text-xl font-black text-slate-900 dark:text-white mt-0.5">{insights.total_leads}</p>
          <p className="text-[10px] text-slate-400 mt-0.5">
            Msg {insights.channels.internal_message} · WA {insights.channels.whatsapp} · Call {insights.channels.phone}
          </p>
        </div>

        <div className="p-3.5 rounded-2xl bg-white dark:bg-neutral-900 border border-slate-100 dark:border-neutral-800">
          <p className="text-[11px] font-semibold text-slate-500 uppercase">Verified Sales</p>
          <p className="text-xl font-black text-emerald-600 mt-0.5">{insights.mutually_confirmed_sales}</p>
          <p className="text-[10px] text-slate-400 mt-0.5">
            {insights.seller_reported_sales} reported by you
          </p>
        </div>

        <div className="p-3.5 rounded-2xl bg-white dark:bg-neutral-900 border border-slate-100 dark:border-neutral-800">
          <p className="text-[11px] font-semibold text-slate-500 uppercase">Reporting Rate</p>
          <p className="text-xl font-black text-sky-600 mt-0.5">{insights.seller_reporting_rate}%</p>
          <p className="text-[10px] text-slate-400 mt-0.5">Lead-to-reported</p>
        </div>

        <div className="p-3.5 rounded-2xl bg-white dark:bg-neutral-900 border border-slate-100 dark:border-neutral-800">
          <p className="text-[11px] font-semibold text-slate-500 uppercase">Verified Value</p>
          <p className="text-xl font-black text-slate-900 dark:text-white mt-0.5">
            KES {insights.verified_transaction_value.toLocaleString()}
          </p>
          <p className="text-[10px] text-slate-400 mt-0.5">Mutually confirmed</p>
        </div>
      </div>
    </div>
  );
};

interface SellerSaleReportModalProps {
  products: Array<{ id: number; title_en?: string; title?: string; price?: number; currency?: string; is_sold?: boolean }>;
  initialProductId?: number;
  onClose: () => void;
  onSuccess: () => void;
}

export const SellerSaleReportModal: React.FC<SellerSaleReportModalProps> = ({
  products,
  initialProductId,
  onClose,
  onSuccess,
}) => {
  const availableProducts = products.filter((p) => !p.is_sold);
  const [productId, setProductId] = useState<number>(
    initialProductId || availableProducts[0]?.id || products[0]?.id || 0
  );
  const [origin, setOrigin] = useState<'suqafuran' | 'external'>('suqafuran');
  const [finalPrice, setFinalPrice] = useState<string>('');
  const [leadId, setLeadId] = useState<string>('');
  const [leads, setLeads] = useState<SellerLeadItem[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!productId) return;
    attributionService
      .getSellerLeads(productId)
      .then((res) => setLeads(res.leads || []))
      .catch(() => setLeads([]));
  }, [productId]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!productId) return;
    setSubmitting(true);
    setError('');
    try {
      await attributionService.reportSale({
        product_id: productId,
        origin,
        final_price: finalPrice.trim() ? Number(finalPrice) : undefined,
        lead_id: leadId ? Number(leadId) : undefined,
        mark_listing_sold: true,
      });
      onSuccess();
      onClose();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to report sale.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-[1000] bg-black/50 backdrop-blur-xs flex items-center justify-center p-4">
      <div className="w-full max-w-lg rounded-3xl bg-white dark:bg-neutral-950 border border-slate-200 dark:border-neutral-800 shadow-2xl overflow-hidden">
        <div className="px-6 py-4 border-b border-slate-100 dark:border-neutral-800 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <ShieldCheck className="w-5 h-5 text-orange-500" />
            <h3 className="text-base font-black text-slate-900 dark:text-white">Report Product as Sold</h3>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-6 space-y-4">
          {error && (
            <div className="p-3 rounded-xl bg-red-50 border border-red-200 text-xs font-semibold text-red-700">
              {error}
            </div>
          )}

          <div>
            <label className="block text-xs font-bold uppercase text-slate-600 dark:text-neutral-300 mb-1.5">
              Product
            </label>
            <select
              value={productId}
              onChange={(e) => setProductId(Number(e.target.value))}
              className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 dark:border-neutral-800 bg-slate-50 dark:bg-neutral-900 text-sm font-medium"
            >
              {(availableProducts.length > 0 ? availableProducts : products).map((p) => (
                <option key={p.id} value={p.id}>
                  {p.title_en || p.title || `Listing #${p.id}`}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-xs font-bold uppercase text-slate-600 dark:text-neutral-300 mb-1.5">
              Where did the buyer originate?
            </label>
            <div className="grid grid-cols-2 gap-2.5">
              <button
                type="button"
                onClick={() => setOrigin('suqafuran')}
                className={`py-2.5 px-3 rounded-xl border text-xs font-bold transition-all ${
                  origin === 'suqafuran'
                    ? 'border-orange-500 bg-orange-50 text-orange-700'
                    : 'border-slate-200 text-slate-600'
                }`}
              >
                Suqafuran Buyer
              </button>
              <button
                type="button"
                onClick={() => setOrigin('external')}
                className={`py-2.5 px-3 rounded-xl border text-xs font-bold transition-all ${
                  origin === 'external'
                    ? 'border-sky-500 bg-sky-50 text-sky-700'
                    : 'border-slate-200 text-slate-600'
                }`}
              >
                Sold Elsewhere
              </button>
            </div>
          </div>

          {origin === 'suqafuran' && leads.length > 0 && (
            <div>
              <label className="block text-xs font-bold uppercase text-slate-600 dark:text-neutral-300 mb-1.5">
                Associate with Lead (Optional)
              </label>
              <select
                value={leadId}
                onChange={(e) => setLeadId(e.target.value)}
                className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 dark:border-neutral-800 bg-slate-50 dark:bg-neutral-900 text-sm font-medium"
              >
                <option value="">Not linked / Direct</option>
                {leads.map((l) => (
                  <option key={l.id} value={l.id}>
                    {l.lead_uid} — {l.buyer_label} ({l.contact_channel.replace('_', ' ')})
                  </option>
                ))}
              </select>
            </div>
          )}

          <div>
            <label className="block text-xs font-bold uppercase text-slate-600 dark:text-neutral-300 mb-1.5">
              Final Selling Price (Optional)
            </label>
            <div className="relative">
              <DollarSign className="w-4 h-4 text-slate-400 absolute left-3.5 top-3" />
              <input
                type="number"
                min="0"
                step="0.01"
                value={finalPrice}
                onChange={(e) => setFinalPrice(e.target.value)}
                placeholder="Leave blank to use listing price"
                className="w-full pl-9 pr-4 py-2.5 rounded-xl border border-slate-200 dark:border-neutral-800 bg-slate-50 dark:bg-neutral-900 text-sm"
              />
            </div>
          </div>

          <div className="flex justify-end gap-2.5 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2.5 rounded-xl border border-slate-200 text-xs font-bold text-slate-600 hover:bg-slate-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting || !productId}
              className="inline-flex items-center gap-1.5 px-5 py-2.5 rounded-xl bg-orange-500 hover:bg-orange-600 text-white text-xs font-bold disabled:opacity-50"
            >
              <CheckCircle2 className="w-4 h-4" />
              {submitting ? 'Saving...' : 'Confirm Sale Report'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
