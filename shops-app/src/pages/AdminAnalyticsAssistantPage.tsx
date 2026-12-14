import React, { useState, useEffect, useRef } from 'react';
import { useSearchParams } from 'react-router-dom';
import { DashboardLayout } from '@/components/DashboardLayout';
import { ADMIN_NAV_ITEMS } from '@/navigation';
import { AnalyticsTabs } from '@/components/analytics/AnalyticsTabs';
import {
  Sparkles,
  Send,
  Bot,
  User as UserIcon,
  Lightbulb,
  ArrowRight,
  RefreshCw,
  HelpCircle,
  TrendingUp,
  MapPin,
  Store,
} from 'lucide-react';
import api from '@/lib/api';

interface Message {
  id: string;
  sender: 'user' | 'assistant';
  content: string;
  timestamp: string;
}

const STARTER_PROMPTS = [
  {
    icon: TrendingUp,
    label: 'Marketplace Growth',
    question: 'What is driving the recent growth in listing creation and searches across top categories?',
  },
  {
    icon: Lightbulb,
    label: 'Unmet Buyer Demand',
    question: 'Which zero-result or unmet buyer searches should we recruit new merchants for this week?',
  },
  {
    icon: Store,
    label: 'Seller Response Velocity',
    question: 'How can we reduce the seller response time gap and get more storefronts verified?',
  },
  {
    icon: MapPin,
    label: 'Regional Expansion',
    question: 'How do marketplace activity and conversion rates compare between Nairobi and Mogadishu?',
  },
];

export default function AdminAnalyticsAssistantPage() {
  const [searchParams] = useSearchParams();
  const initialTopic = searchParams.get('topic');

  const [messages, setMessages] = useState<Message[]>([
    {
      id: 'welcome',
      sender: 'assistant',
      content: `### Welcome to Suqafuran Marketplace Intelligence AI
I am your executive analytics assistant grounded in real database activity, buyer searches, shop verifications, and listing trends across Kenya and Somalia.

Ask any question about marketplace dynamics, and I will structure every answer into:
### 1. What is happening?
### 2. Why does it matter?
### 3. What should we do next?`,
      timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
    },
  ]);

  const [inputQuestion, setInputQuestion] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const messagesEndRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (initialTopic) {
      handleSend(`Provide an executive overview of performance and key opportunities for ${initialTopic}.`);
    }
  }, [initialTopic]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  const handleSend = async (questionText?: string) => {
    const textToSend = questionText || inputQuestion;
    if (!textToSend.trim() || isLoading) return;

    const userMessage: Message = {
      id: `user-${Date.now()}`,
      sender: 'user',
      content: textToSend.trim(),
      timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
    };

    setMessages((prev) => [...prev, userMessage]);
    setInputQuestion('');
    setIsLoading(true);

    try {
      const res = await api.post('/admin/analytics/assistant/chat', {
        question: textToSend.trim(),
        context: {
          requested_from: 'AdminAnalyticsAssistantPage',
          timestamp: new Date().toISOString(),
        },
      });

      const assistantMessage: Message = {
        id: `assistant-${Date.now()}`,
        sender: 'assistant',
        content: res.data.answer || 'No response returned.',
        timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      };

      setMessages((prev) => [...prev, assistantMessage]);
    } catch (err: any) {
      console.error('AI chat failed:', err);
      const errorMessage: Message = {
        id: `err-${Date.now()}`,
        sender: 'assistant',
        content: `### 1. What is happening?
We were unable to connect to the AI model or database analytics endpoint at this moment.

### 2. Why does it matter?
Executive decision-making requires dependable access to real-time intelligence.

### 3. What should we do next?
- Verify that your admin token is active.
- Ensure the FastAPI backend server is running and GROQ_API_KEY is configured.`,
        timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      };
      setMessages((prev) => [...prev, errorMessage]);
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <DashboardLayout title="AI Analytics Assistant" navItems={ADMIN_NAV_ITEMS} userRole="admin">
      <div className="min-h-screen bg-slate-50 dark:bg-neutral-950 flex flex-col">
        {/* Navigation Tabs */}
        <AnalyticsTabs />

        {/* Page Container */}
        <div className="flex-1 max-w-[1600px] w-full mx-auto p-4 sm:p-6 flex flex-col">
          {/* Header */}
          <div className="mb-6 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div>
              <div className="flex items-center gap-2.5">
                <div className="w-9 h-9 rounded-xl bg-gradient-to-tr from-purple-600 to-indigo-600 flex items-center justify-center text-white shadow-sm">
                  <Sparkles className="w-5 h-5" />
                </div>
                <div>
                  <h1 className="text-xl sm:text-2xl font-bold text-slate-900 dark:text-white">
                    AI Analytics Assistant
                  </h1>
                  <p className="text-xs sm:text-sm text-slate-500 dark:text-neutral-400">
                    Conversational marketplace interpreter for executive decision-makers
                  </p>
                </div>
              </div>
            </div>

            <button
              onClick={() => {
                setMessages([
                  {
                    id: 'welcome',
                    sender: 'assistant',
                    content: `### Resetting Conversation
How can I assist you with Suqafuran marketplace metrics today?`,
                    timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
                  },
                ]);
              }}
              className="inline-flex items-center gap-2 px-3 py-1.5 rounded-lg border border-slate-200 dark:border-neutral-800 text-xs font-medium text-slate-600 dark:text-neutral-300 hover:bg-white dark:hover:bg-neutral-900 shadow-xs self-start sm:self-auto"
            >
              <RefreshCw className="w-3.5 h-3.5" />
              Reset Chat
            </button>
          </div>

          {/* Starter Prompts Bar */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5 mb-6">
            {STARTER_PROMPTS.map((prompt, i) => {
              const Icon = prompt.icon;
              return (
                <button
                  key={i}
                  onClick={() => handleSend(prompt.question)}
                  className="text-left p-3 rounded-xl bg-white dark:bg-neutral-900 border border-slate-200 dark:border-neutral-800 hover:border-purple-300 dark:hover:border-purple-800 hover:shadow-xs transition-all group"
                >
                  <div className="flex items-center gap-2 text-xs font-semibold text-slate-700 dark:text-neutral-300 mb-1 group-hover:text-purple-600 dark:group-hover:text-purple-400">
                    <Icon className="w-3.5 h-3.5" />
                    <span>{prompt.label}</span>
                  </div>
                  <p className="text-[11px] text-slate-500 dark:text-neutral-400 line-clamp-2 leading-relaxed">
                    "{prompt.question}"
                  </p>
                </button>
              );
            })}
          </div>

          {/* Chat Messages Log */}
          <div className="flex-1 bg-white dark:bg-neutral-900 border border-slate-200 dark:border-neutral-800 rounded-2xl p-4 sm:p-6 shadow-sm flex flex-col justify-between min-h-[460px]">
            <div className="space-y-5 overflow-y-auto max-h-[520px] pr-2">
              {messages.map((msg) => (
                <div
                  key={msg.id}
                  className={`flex gap-3 ${msg.sender === 'user' ? 'justify-end' : 'justify-start'}`}
                >
                  {msg.sender === 'assistant' && (
                    <div className="flex-shrink-0 w-8 h-8 rounded-full bg-purple-100 dark:bg-purple-950 text-purple-600 dark:text-purple-300 flex items-center justify-center font-bold text-xs mt-1">
                      <Bot className="w-4 h-4" />
                    </div>
                  )}

                  <div
                    className={`max-w-2xl rounded-2xl px-4 py-3.5 text-xs sm:text-sm ${
                      msg.sender === 'user'
                        ? 'bg-orange-600 text-white rounded-tr-none'
                        : 'bg-slate-50 dark:bg-neutral-800/80 border border-slate-200/80 dark:border-neutral-700/80 text-slate-900 dark:text-white rounded-tl-none leading-relaxed'
                    }`}
                  >
                    {/* Render Markdown / Sections */}
                    <div className="space-y-2 whitespace-pre-line">
                      {msg.content}
                    </div>
                    <div
                      className={`text-[10px] mt-2 ${
                        msg.sender === 'user' ? 'text-orange-200 text-right' : 'text-slate-400'
                      }`}
                    >
                      {msg.timestamp}
                    </div>
                  </div>

                  {msg.sender === 'user' && (
                    <div className="flex-shrink-0 w-8 h-8 rounded-full bg-orange-100 dark:bg-orange-950 text-orange-600 flex items-center justify-center font-bold text-xs mt-1">
                      <UserIcon className="w-4 h-4" />
                    </div>
                  )}
                </div>
              ))}

              {isLoading && (
                <div className="flex gap-3 items-center text-slate-400 text-xs py-2">
                  <div className="w-8 h-8 rounded-full bg-purple-100 dark:bg-purple-950 text-purple-600 flex items-center justify-center animate-pulse">
                    <Sparkles className="w-4 h-4" />
                  </div>
                  <span>Analyzing marketplace metrics and framing recommendations...</span>
                </div>
              )}
              <div ref={messagesEndRef} />
            </div>

            {/* Input Bar */}
            <form
              onSubmit={(e) => {
                e.preventDefault();
                handleSend();
              }}
              className="mt-4 pt-4 border-t border-slate-100 dark:border-neutral-800 flex gap-2"
            >
              <input
                type="text"
                value={inputQuestion}
                onChange={(e) => setInputQuestion(e.target.value)}
                placeholder="Ask about buyer searches, seller performance, conversion rates, or regional hubs..."
                className="flex-1 bg-slate-50 dark:bg-neutral-800 border border-slate-200 dark:border-neutral-700 rounded-xl px-4 py-2.5 text-xs sm:text-sm text-slate-900 dark:text-white placeholder-slate-400 focus:outline-hidden focus:ring-2 focus:ring-purple-500"
                disabled={isLoading}
              />
              <button
                type="submit"
                disabled={!inputQuestion.trim() || isLoading}
                className="px-4 py-2.5 rounded-xl bg-purple-600 hover:bg-purple-700 disabled:opacity-50 text-white font-medium text-xs sm:text-sm flex items-center gap-1.5 shadow-sm transition-all"
              >
                <span>Ask AI</span>
                <Send className="w-3.5 h-3.5" />
              </button>
            </form>
          </div>
        </div>
      </div>
    </DashboardLayout>
  );
}
