import React, { useEffect, useState } from 'react';
import { CheckCircle2, Clock, HelpCircle, Lock, MessageSquare, ShieldCheck, XCircle } from 'lucide-react';
import {
  attributionService,
  type BuyerFollowUpItem,
  type BuyerFollowUpOutcome,
} from '@/services/attributionService';

export const BuyerFollowUpsPanel: React.FC = () => {
  const [loading, setLoading] = useState(true);
  const [followUps, setFollowUps] = useState<BuyerFollowUpItem[]>([]);
  const [optedOut, setOptedOut] = useState(false);
  const [submittingId, setSubmittingId] = useState<number | null>(null);
  const [feedbackBanner, setFeedbackBanner] = useState<string>('');

  const load = async () => {
    setLoading(true);
    try {
      const data = await attributionService.getBuyerFollowUps();
      setOptedOut(data.opted_out);
      setFollowUps(data.follow_ups || []);
    } catch {
      // ignore when unauthenticated or unavailable
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const handleToggleOptOut = async () => {
    const nextAllow = optedOut;
    try {
      await attributionService.updateFollowUpPreferences(nextAllow);
      setOptedOut(!nextAllow);
      if (nextAllow) {
        void load();
      } else {
        setFollowUps([]);
      }
    } catch {}
  };

  const handleSubmit = async (leadId: number, outcome: BuyerFollowUpOutcome) => {
    setSubmittingId(leadId);
    setFeedbackBanner('');
    try {
      const res = await attributionService.submitBuyerFollowUp(leadId, outcome);
      setFollowUps((prev) => prev.filter((item) => item.lead_id !== leadId));
      setFeedbackBanner(
        res?.classification === 'mutually_confirmed'
          ? 'Thank you! Your purchase confirmation matched the seller report.'
          : 'Thank you! Your response has been recorded privately.'
      );
    } catch {
      setFeedbackBanner('Could not submit response right now. Please try again.');
    } finally {
      setSubmittingId(null);
    }
  };

  return (
    <div className="p-6 sm:p-7 rounded-3xl bg-white dark:bg-neutral-950 border border-gray-200 dark:border-neutral-800 shadow-sm space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h3 className="text-lg font-black text-gray-900 dark:text-white flex items-center gap-2">
            <ShieldCheck className="w-5 h-5 text-sky-600" />
            Purchase Follow-ups &amp; Privacy
          </h3>
          <p className="text-xs text-gray-500 dark:text-neutral-400 mt-1">
            Confirm whether an inquiry resulted in a purchase. No phone numbers or payment details are ever requested.
          </p>
        </div>

        <button
          type="button"
          onClick={handleToggleOptOut}
          className={`px-3.5 py-2 rounded-xl text-xs font-bold border transition-colors shrink-0 ${
            optedOut
              ? 'bg-slate-100 text-slate-700 border-slate-300 dark:bg-neutral-900 dark:text-neutral-300 dark:border-neutral-700'
              : 'bg-sky-50 text-sky-700 border-sky-200 dark:bg-sky-950/30 dark:text-sky-300 dark:border-sky-800'
          }`}
        >
          {optedOut ? 'Follow-ups Paused (Click to Enable)' : 'Follow-up Check-ins: On'}
        </button>
      </div>

      {feedbackBanner && (
        <div className="px-4 py-3 rounded-xl bg-emerald-50 dark:bg-emerald-950/30 border border-emerald-200 dark:border-emerald-800 text-xs font-semibold text-emerald-800 dark:text-emerald-300">
          {feedbackBanner}
        </div>
      )}

      {loading ? (
        <div className="text-xs text-gray-400 py-4">Loading recent inquiries...</div>
      ) : optedOut ? (
        <div className="text-xs text-gray-500 dark:text-neutral-400 py-3 flex items-center gap-2">
          <Lock className="w-4 h-4 text-gray-400" />
          You have opted out of automated purchase follow-ups.
        </div>
      ) : followUps.length === 0 ? (
        <div className="text-xs text-gray-500 dark:text-neutral-400 py-2">
          No pending inquiry follow-ups right now.
        </div>
      ) : (
        <div className="space-y-3">
          {followUps.map((item) => {
            const busy = submittingId === item.lead_id;
            return (
              <div
                key={item.lead_id}
                className="p-4 rounded-2xl bg-slate-50 dark:bg-neutral-900 border border-slate-200/80 dark:border-neutral-800 flex flex-col lg:flex-row lg:items-center justify-between gap-4"
              >
                <div className="space-y-1 min-w-0">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="text-sm font-bold text-gray-900 dark:text-white truncate">
                      {item.product_title}
                    </span>
                    {item.seller_reported_sold && (
                      <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-amber-100 text-amber-800">
                        Seller marked sold
                      </span>
                    )}
                  </div>
                  <p className="text-xs text-gray-500 dark:text-neutral-400 flex items-center gap-2 flex-wrap">
                    <MessageSquare className="w-3.5 h-3.5" />
                    <span>{item.seller_name}</span>
                    <span>•</span>
                    <span className="capitalize">{item.contact_channel.replace('_', ' ')}</span>
                    {item.asking_price != null && (
                      <>
                        <span>•</span>
                        <span>{item.currency} {item.asking_price.toLocaleString()}</span>
                      </>
                    )}
                  </p>
                </div>

                <div className="flex flex-wrap gap-2 shrink-0">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => handleSubmit(item.lead_id, 'purchased')}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold transition-colors disabled:opacity-50"
                  >
                    <CheckCircle2 className="w-3.5 h-3.5" />
                    Purchased
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => handleSubmit(item.lead_id, 'negotiating')}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-sky-100 hover:bg-sky-200 text-sky-800 text-xs font-bold transition-colors disabled:opacity-50"
                  >
                    <Clock className="w-3.5 h-3.5" />
                    Negotiating
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => handleSubmit(item.lead_id, 'not_purchased')}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-slate-200 hover:bg-slate-300 text-slate-800 text-xs font-bold transition-colors disabled:opacity-50"
                  >
                    <XCircle className="w-3.5 h-3.5" />
                    Not Purchased
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => handleSubmit(item.lead_id, 'prefer_not_to_disclose')}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-slate-300 dark:border-neutral-700 text-slate-600 dark:text-neutral-300 hover:bg-slate-100 dark:hover:bg-neutral-800 text-xs font-semibold transition-colors disabled:opacity-50"
                  >
                    <HelpCircle className="w-3.5 h-3.5" />
                    Prefer Not to Say
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
