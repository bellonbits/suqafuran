import React, { useState } from 'react';
import { Sparkles, ArrowRight, Lightbulb, ChevronDown, ChevronUp, AlertCircle, CheckCircle2 } from 'lucide-react';
import { Link } from 'react-router-dom';

export interface AIInsightItem {
  title: string;
  what: string;
  why: string;
  action: string;
  impact?: 'High' | 'Medium' | 'Low';
  tag?: string;
}

interface AIInsightsWidgetProps {
  dashboardName: string;
  insights: AIInsightItem[];
  isLoading?: boolean;
}

export function AIInsightsWidget({
  dashboardName,
  insights,
  isLoading = false,
}: AIInsightsWidgetProps) {
  const [expandedIndex, setExpandedIndex] = useState<number | null>(0);

  const toggleExpand = (index: number) => {
    setExpandedIndex(expandedIndex === index ? null : index);
  };

  return (
    <div className="bg-gradient-to-br from-purple-50/60 via-white to-amber-50/30 dark:from-purple-950/20 dark:via-neutral-900 dark:to-neutral-900 border border-purple-200/70 dark:border-purple-900/40 rounded-xl p-4 sm:p-5 shadow-sm">
      {/* Widget Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
        <div className="flex items-center gap-2.5">
          <div className="w-8 h-8 rounded-lg bg-gradient-to-tr from-purple-600 to-indigo-600 flex items-center justify-center text-white shadow-sm">
            <Sparkles className="w-4 h-4" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h3 className="font-bold text-slate-900 dark:text-white text-sm sm:text-base">
                AI Executive Intelligence &bull; {dashboardName}
              </h3>
              <span className="text-[10px] font-semibold uppercase tracking-wider px-2 py-0.5 rounded-full bg-purple-100 dark:bg-purple-950/60 text-purple-700 dark:text-purple-300">
                Grounded Analysis
              </span>
            </div>
            <p className="text-xs text-slate-500 dark:text-neutral-400 mt-0.5">
              Three-part strategic interpretation: What is happening &bull; Why it matters &bull; Recommended action
            </p>
          </div>
        </div>

        <Link
          to={`/admin-dashboard/analytics/assistant?topic=${encodeURIComponent(dashboardName)}`}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-purple-600 hover:bg-purple-700 text-white shadow-sm transition-all whitespace-nowrap self-start sm:self-auto"
        >
          <span>Deep Dive with AI</span>
          <ArrowRight className="w-3.5 h-3.5" />
        </Link>
      </div>

      {/* Insights List */}
      {isLoading ? (
        <div className="py-8 text-center text-slate-400 text-xs">
          Synthesizing real-time analytics data with AI...
        </div>
      ) : (
        <div className="space-y-3">
          {insights.map((item, idx) => {
            const isExpanded = expandedIndex === idx;
            return (
              <div
                key={idx}
                className="bg-white/80 dark:bg-neutral-800/80 backdrop-blur-sm border border-slate-200/80 dark:border-neutral-700/80 rounded-lg p-3.5 transition-all shadow-xs"
              >
                <button
                  type="button"
                  onClick={() => toggleExpand(idx)}
                  className="w-full text-left flex items-start justify-between gap-3 focus:outline-hidden"
                >
                  <div className="flex items-start gap-2.5">
                    <span className="flex-shrink-0 w-5 h-5 rounded-full bg-purple-100 dark:bg-purple-950 text-purple-700 dark:text-purple-300 text-xs font-bold flex items-center justify-center mt-0.5">
                      {idx + 1}
                    </span>
                    <div>
                      <div className="font-semibold text-slate-900 dark:text-white text-xs sm:text-sm">
                        {item.title}
                      </div>
                      <div className="flex items-center gap-2 mt-1">
                        {item.tag && (
                          <span className="text-[10px] px-2 py-0.5 rounded-sm bg-slate-100 dark:bg-neutral-700 text-slate-600 dark:text-neutral-300 font-medium">
                            {item.tag}
                          </span>
                        )}
                        {item.impact && (
                          <span
                            className={`text-[10px] px-2 py-0.5 rounded-sm font-semibold ${
                              item.impact === 'High'
                                ? 'bg-amber-100 text-amber-800 dark:bg-amber-950/60 dark:text-amber-300'
                                : 'bg-slate-100 text-slate-700 dark:bg-neutral-700 dark:text-neutral-300'
                            }`}
                          >
                            {item.impact} Impact
                          </span>
                        )}
                      </div>
                    </div>
                  </div>
                  <div className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 mt-1">
                    {isExpanded ? (
                      <ChevronUp className="w-4 h-4" />
                    ) : (
                      <ChevronDown className="w-4 h-4" />
                    )}
                  </div>
                </button>

                {/* Structured 3-part Expansion */}
                {isExpanded && (
                  <div className="mt-3 pt-3 border-t border-slate-100 dark:border-neutral-700/60 grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
                    <div className="bg-slate-50 dark:bg-neutral-900/60 p-2.5 rounded-md">
                      <div className="font-bold text-slate-800 dark:text-neutral-200 flex items-center gap-1.5 mb-1 text-[11px] uppercase tracking-wider">
                        <span className="w-1.5 h-1.5 rounded-full bg-blue-500" />
                        1. What is happening?
                      </div>
                      <p className="text-slate-600 dark:text-neutral-300 leading-relaxed">
                        {item.what}
                      </p>
                    </div>

                    <div className="bg-slate-50 dark:bg-neutral-900/60 p-2.5 rounded-md">
                      <div className="font-bold text-slate-800 dark:text-neutral-200 flex items-center gap-1.5 mb-1 text-[11px] uppercase tracking-wider">
                        <span className="w-1.5 h-1.5 rounded-full bg-purple-500" />
                        2. Why does it matter?
                      </div>
                      <p className="text-slate-600 dark:text-neutral-300 leading-relaxed">
                        {item.why}
                      </p>
                    </div>

                    <div className="bg-emerald-50/60 dark:bg-emerald-950/30 p-2.5 rounded-md border border-emerald-100 dark:border-emerald-900/40">
                      <div className="font-bold text-emerald-800 dark:text-emerald-300 flex items-center gap-1.5 mb-1 text-[11px] uppercase tracking-wider">
                        <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400" />
                        3. What to do next?
                      </div>
                      <p className="text-slate-700 dark:text-neutral-200 font-medium leading-relaxed">
                        {item.action}
                      </p>
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
