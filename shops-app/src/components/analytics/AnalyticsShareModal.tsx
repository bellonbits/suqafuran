import React, { useState } from 'react';
import {
  Share2,
  Copy,
  Check,
  QrCode,
  FileText,
  Mail,
  MessageCircle,
  Printer,
  X,
  ExternalLink,
  Sparkles,
} from 'lucide-react';

interface AnalyticsShareModalProps {
  isOpen: boolean;
  onClose: () => void;
  activeTab: string;
  tabTitle: string;
  period: string;
  summaryStats?: {
    label: string;
    value: string | number;
    delta?: string;
  }[];
  keyAiInsight?: string;
}

export function AnalyticsShareModal({
  isOpen,
  onClose,
  activeTab,
  tabTitle,
  period,
  summaryStats = [],
  keyAiInsight,
}: AnalyticsShareModalProps) {
  const [copiedLink, setCopiedLink] = useState(false);
  const [copiedBrief, setCopiedBrief] = useState(false);
  const [activeTabMode, setActiveTabMode] = useState<'link' | 'brief' | 'qr'>('link');

  if (!isOpen) return null;

  // Construct absolute shareable URL
  const baseUrl = typeof window !== 'undefined' ? window.location.origin : 'https://suqafuran.com';
  const shareUrl = `${baseUrl}/admin-dashboard/analytics?tab=${encodeURIComponent(activeTab)}&period=${encodeURIComponent(period)}`;

  // Construct executive text snippet
  const periodLabel = period === 'today' ? 'Today' : period === '7d' ? 'Last 7 Days' : period === '90d' ? 'Last 90 Days' : 'Last 30 Days';
  const statsLines = summaryStats
    .slice(0, 4)
    .map((s) => `• ${s.label}: ${s.value} ${s.delta ? `(${s.delta})` : ''}`)
    .join('\n');

  const executiveBrief = `📊 *Suqafuran Marketplace Intelligence*
*View:* ${tabTitle} (${periodLabel})

${statsLines || '• Real-time marketplace telemetry and catalog health'}
${keyAiInsight ? `\n💡 *Key AI Finding:* ${keyAiInsight}\n` : ''}
🔗 *Direct Dashboard Link:*
${shareUrl}`;

  const handleCopyLink = () => {
    navigator.clipboard.writeText(shareUrl);
    setCopiedLink(true);
    setTimeout(() => setCopiedLink(false), 2500);
  };

  const handleCopyBrief = () => {
    navigator.clipboard.writeText(executiveBrief);
    setCopiedBrief(true);
    setTimeout(() => setCopiedBrief(false), 2500);
  };

  const handleWhatsAppShare = () => {
    const text = encodeURIComponent(executiveBrief);
    window.open(`https://api.whatsapp.com/send?text=${text}`, '_blank');
  };

  const handleEmailShare = () => {
    const subject = encodeURIComponent(`Suqafuran Analytics: ${tabTitle} (${periodLabel})`);
    const body = encodeURIComponent(executiveBrief);
    window.open(`mailto:?subject=${subject}&body=${body}`, '_blank');
  };

  const handlePrint = () => {
    window.print();
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/60 backdrop-blur-xs flex items-center justify-center p-4 animate-in fade-in duration-200">
      <div className="bg-white dark:bg-neutral-900 border border-slate-200 dark:border-neutral-800 rounded-3xl max-w-lg w-full p-5 sm:p-6 shadow-2xl relative">
        {/* Close Button */}
        <button
          onClick={onClose}
          className="absolute top-4 right-4 p-2 rounded-xl bg-slate-100 dark:bg-neutral-800 text-slate-500 hover:text-slate-800 dark:hover:text-white transition-colors"
        >
          <X className="w-4 h-4" />
        </button>

        {/* Modal Header */}
        <div className="flex items-center gap-3 mb-5">
          <div className="w-10 h-10 rounded-2xl bg-gradient-to-tr from-orange-600 to-amber-500 flex items-center justify-center text-white shadow-md">
            <Share2 className="w-5 h-5" />
          </div>
          <div>
            <h3 className="text-base sm:text-lg font-bold text-slate-900 dark:text-white flex items-center gap-2">
              Share Analytics View
              <span className="text-[10px] uppercase font-bold tracking-wider px-2 py-0.5 rounded-full bg-orange-100 dark:bg-orange-950 text-orange-700 dark:text-orange-300">
                Live Tab
              </span>
            </h3>
            <p className="text-xs text-slate-500 dark:text-neutral-400">
              Share current tab ({tabTitle}) with filters preserved
            </p>
          </div>
        </div>

        {/* Share Mode Toggle */}
        <div className="flex bg-slate-100 dark:bg-neutral-800 p-1 rounded-xl mb-4 text-xs font-semibold">
          <button
            onClick={() => setActiveTabMode('link')}
            className={`flex-1 py-1.5 rounded-lg transition-all ${
              activeTabMode === 'link'
                ? 'bg-white dark:bg-neutral-900 text-slate-900 dark:text-white shadow-xs'
                : 'text-slate-500 hover:text-slate-900 dark:hover:text-white'
            }`}
          >
            Direct Link
          </button>
          <button
            onClick={() => setActiveTabMode('brief')}
            className={`flex-1 py-1.5 rounded-lg transition-all ${
              activeTabMode === 'brief'
                ? 'bg-white dark:bg-neutral-900 text-slate-900 dark:text-white shadow-xs'
                : 'text-slate-500 hover:text-slate-900 dark:hover:text-white'
            }`}
          >
            Executive Brief
          </button>
          <button
            onClick={() => setActiveTabMode('qr')}
            className={`flex-1 py-1.5 rounded-lg transition-all ${
              activeTabMode === 'qr'
                ? 'bg-white dark:bg-neutral-900 text-slate-900 dark:text-white shadow-xs'
                : 'text-slate-500 hover:text-slate-900 dark:hover:text-white'
            }`}
          >
            Mobile QR Code
          </button>
        </div>

        {/* Content based on Active Mode */}
        {activeTabMode === 'link' && (
          <div className="space-y-4">
            <div>
              <label className="block text-xs font-semibold text-slate-700 dark:text-neutral-300 mb-1.5">
                Target URL (Includes Active Tab & Period):
              </label>
              <div className="flex items-center gap-2">
                <input
                  type="text"
                  readOnly
                  value={shareUrl}
                  className="flex-1 text-xs px-3 py-2.5 bg-slate-50 dark:bg-neutral-800/80 border border-slate-200 dark:border-neutral-700 rounded-xl text-slate-700 dark:text-neutral-200 font-mono select-all focus:outline-hidden"
                />
                <button
                  onClick={handleCopyLink}
                  className={`px-3.5 py-2.5 rounded-xl font-semibold text-xs flex items-center gap-1.5 shadow-sm transition-all whitespace-nowrap ${
                    copiedLink
                      ? 'bg-emerald-600 text-white'
                      : 'bg-orange-600 hover:bg-orange-700 text-white'
                  }`}
                >
                  {copiedLink ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
                  <span>{copiedLink ? 'Copied!' : 'Copy Link'}</span>
                </button>
              </div>
            </div>

            {/* Quick 1-click Dispatch Buttons */}
            <div>
              <span className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider block mb-2">
                Fast Team Channels
              </span>
              <div className="grid grid-cols-3 gap-2">
                <button
                  onClick={handleWhatsAppShare}
                  className="flex items-center justify-center gap-2 p-2.5 rounded-xl border border-slate-200 dark:border-neutral-700 hover:border-emerald-500 dark:hover:border-emerald-500 hover:bg-emerald-50/50 dark:hover:bg-emerald-950/20 text-xs font-medium text-slate-700 dark:text-neutral-200 transition-all"
                >
                  <MessageCircle className="w-4 h-4 text-emerald-500" />
                  <span>WhatsApp</span>
                </button>
                <button
                  onClick={handleEmailShare}
                  className="flex items-center justify-center gap-2 p-2.5 rounded-xl border border-slate-200 dark:border-neutral-700 hover:border-blue-500 dark:hover:border-blue-500 hover:bg-blue-50/50 dark:hover:bg-blue-950/20 text-xs font-medium text-slate-700 dark:text-neutral-200 transition-all"
                >
                  <Mail className="w-4 h-4 text-blue-500" />
                  <span>Email</span>
                </button>
                <button
                  onClick={handlePrint}
                  className="flex items-center justify-center gap-2 p-2.5 rounded-xl border border-slate-200 dark:border-neutral-700 hover:bg-slate-50 dark:hover:bg-neutral-800 text-xs font-medium text-slate-700 dark:text-neutral-200 transition-all"
                >
                  <Printer className="w-4 h-4 text-slate-500" />
                  <span>PDF / Print</span>
                </button>
              </div>
            </div>
          </div>
        )}

        {activeTabMode === 'brief' && (
          <div className="space-y-3">
            <div className="bg-slate-50 dark:bg-neutral-800/80 p-3.5 rounded-2xl border border-slate-200 dark:border-neutral-700 text-xs text-slate-700 dark:text-neutral-300 font-mono whitespace-pre-wrap max-h-48 overflow-y-auto leading-relaxed">
              {executiveBrief}
            </div>
            <button
              onClick={handleCopyBrief}
              className={`w-full py-2.5 rounded-xl font-semibold text-xs flex items-center justify-center gap-2 shadow-sm transition-all ${
                copiedBrief
                  ? 'bg-emerald-600 text-white'
                  : 'bg-orange-600 hover:bg-orange-700 text-white'
              }`}
            >
              {copiedBrief ? <Check className="w-4 h-4" /> : <Copy className="w-4 h-4" />}
              <span>{copiedBrief ? 'Executive Brief Copied!' : 'Copy Executive Brief to Clipboard'}</span>
            </button>
          </div>
        )}

        {activeTabMode === 'qr' && (
          <div className="text-center py-2 space-y-3">
            <div className="w-40 h-40 mx-auto bg-white p-3 rounded-2xl shadow-inner border border-slate-200 flex items-center justify-center">
              {/* High-res dynamic QR Code image via standard api */}
              <img
                src={`https://api.qrserver.com/v1/create-qr-code/?size=150x150&data=${encodeURIComponent(shareUrl)}`}
                alt="QR Code"
                className="w-full h-full object-contain"
              />
            </div>
            <p className="text-xs text-slate-500 dark:text-neutral-400 max-w-xs mx-auto">
              Scan with any mobile phone to open the live <strong>{tabTitle}</strong> view immediately.
            </p>
          </div>
        )}

        {/* Footer info */}
        <div className="mt-5 pt-3 border-t border-slate-100 dark:border-neutral-800 text-[11px] text-slate-400 flex items-center justify-between">
          <span>Target: {tabTitle}</span>
          <span>Scope: {periodLabel}</span>
        </div>
      </div>
    </div>
  );
}
