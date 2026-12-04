/**
 * Suqafuran Standardized Visitor Intelligence SDK (Web, Android & iOS via Capacitor)
 *
 * - Generates UUID v4 event_id for idempotent backend ingestion
 * - Persists anonymous_id & sliding 30-min session_id (5-min active heartbeat)
 * - Batches events (max 15 or every 3s) to POST /api/v1/analytics/batch with retries
 * - Uses navigator.sendBeacon on visibilitychange/pagehide for reliable session_end
 * - Automatically detects platform ('web' | 'android' | 'ios') & captures frontend_error
 * - Gracefully degrades silently if the analytics API is unavailable
 * - Strictly zero PII: never sends emails, phone numbers, passwords, or OTPs
 */

import { API_BASE_URL } from '@/services/api';
import { getPlatform } from '@/lib/capacitor-utils';
import { useAuthStore } from '@/store/useAuth';

export type AnalyticsPlatform = 'web' | 'android' | 'ios';

export type StandardEventName =
  | 'session_start'
  | 'session_end'
  | 'heartbeat'
  | 'page_view'
  | 'view_category'
  | 'search'
  | 'search_results'
  | 'search_no_results'
  | 'view_item'
  | 'favorite_item'
  | 'share_item'
  | 'contact_seller'
  | 'add_to_cart'
  | 'begin_checkout'
  | 'purchase'
  | 'sign_up_started'
  | 'account_type_selected'
  | 'registration_details_submitted'
  | 'verification_started'
  | 'verification_delivered'
  | 'verification_completed'
  | 'verification_failed'
  | 'profile_completed'
  | 'dashboard_reached'
  | 'sign_up_completed'
  | 'login'
  | 'seller_registration_started'
  | 'seller_registration_completed'
  | 'shop_created'
  | 'listing_created'
  | 'listing_image_uploaded'
  | 'listing_published'
  | 'listing_viewed'
  | 'frontend_error';

export interface StandardizedEventPayload {
  event_id: string;
  event_name: StandardEventName;
  session_id: string;
  anonymous_id: string;
  user_id?: number | null;
  platform: AnalyticsPlatform;
  timestamp: string;
  page_url?: string;
  screen_name?: string;
  event_properties: Record<string, unknown>;
  application_version: string;
  is_returning: boolean;
  utm_source?: string;
  utm_medium?: string;
  utm_campaign?: string;
  referrer?: string;
}

const ANON_KEY = 'suqafuran_vi_anon_id';
const SESSION_KEY = 'suqafuran_vi_session';
const SEEN_BEFORE_KEY = 'suqafuran_vi_seen';
const APP_VERSION = '2.1.0';
const SESSION_IDLE_MS = 30 * 60 * 1000; // 30 minutes
const HEARTBEAT_INTERVAL_MS = 120 * 1000; // 2 minutes (keeps 5-min Redis window active)
const FLUSH_INTERVAL_MS = 3000;
const MAX_BATCH_SIZE = 15;
const MAX_QUEUE_SIZE = 100;

function generateUuid(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0;
    const v = c === 'x' ? r : (r & 0x3) | 0x8;
    return v.toString(16);
  });
}

function detectPlatform(): AnalyticsPlatform {
  const plat = getPlatform();
  if (plat === 'android' || plat === 'ios') return plat;
  return 'web';
}

function isInternalAdminPath(path: string): boolean {
  return path.startsWith('/admin') || path.startsWith('/agent');
}

class VisitorIntelligenceClient {
  private queue: StandardizedEventPayload[] = [];
  private flushTimer: ReturnType<typeof setTimeout> | null = null;
  private heartbeatTimer: ReturnType<typeof setInterval> | null = null;
  private initialized = false;
  private retryAttempt = 0;
  private isReturning = false;
  private anonymousId = '';
  private sessionId = '';
  private platform: AnalyticsPlatform = 'web';

  init(): void {
    if (typeof window === 'undefined' || this.initialized) return;
    this.initialized = true;
    this.platform = detectPlatform();
    this.ensureIdentityAndSession();
    this.setupLifecycleListeners();
    this.setupErrorListeners();

    this.heartbeatTimer = setInterval(() => {
      if (document.visibilityState === 'visible') {
        const path = window.location.pathname;
        if (!isInternalAdminPath(path)) {
          this.track('heartbeat', { visibility: 'visible' });
        }
      }
    }, HEARTBEAT_INTERVAL_MS);
  }

  private ensureIdentityAndSession(): void {
    try {
      let anon = localStorage.getItem(ANON_KEY);
      if (!anon) {
        anon = generateUuid();
        localStorage.setItem(ANON_KEY, anon);
        this.isReturning = false;
      } else {
        this.isReturning = localStorage.getItem(SEEN_BEFORE_KEY) === '1';
      }
      this.anonymousId = anon;

      const now = Date.now();
      const rawSess = sessionStorage.getItem(SESSION_KEY);
      let needNewSession = true;
      if (rawSess) {
        const parsed = JSON.parse(rawSess);
        if (parsed?.id && parsed?.lastActive && now - parsed.lastActive < SESSION_IDLE_MS) {
          this.sessionId = parsed.id;
          parsed.lastActive = now;
          sessionStorage.setItem(SESSION_KEY, JSON.stringify(parsed));
          needNewSession = false;
        }
      }

      if (needNewSession) {
        this.sessionId = generateUuid();
        sessionStorage.setItem(SESSION_KEY, JSON.stringify({ id: this.sessionId, lastActive: now }));
        localStorage.setItem(SEEN_BEFORE_KEY, '1');
        if (!isInternalAdminPath(window.location.pathname)) {
          this.track('session_start', {
            landing_page: window.location.pathname + window.location.search,
          });
        }
      }
    } catch {
      this.anonymousId = this.anonymousId || generateUuid();
      this.sessionId = this.sessionId || generateUuid();
    }
  }

  private touchSessionTimestamp(): void {
    try {
      const now = Date.now();
      const raw = sessionStorage.getItem(SESSION_KEY);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (now - (parsed.lastActive || 0) >= SESSION_IDLE_MS) {
          this.sessionId = generateUuid();
          sessionStorage.setItem(SESSION_KEY, JSON.stringify({ id: this.sessionId, lastActive: now }));
          return;
        }
        parsed.lastActive = now;
        sessionStorage.setItem(SESSION_KEY, JSON.stringify(parsed));
      }
    } catch {
      // Ignore storage errors
    }
  }

  private getAttribution(): { utm_source?: string; utm_medium?: string; utm_campaign?: string; referrer?: string } {
    if (typeof window === 'undefined') return {};
    try {
      const stored = sessionStorage.getItem('suqafuran_acquisition_channel');
      if (stored) {
        const p = JSON.parse(stored);
        return {
          utm_source: p.utm_source || undefined,
          utm_medium: p.utm_medium || undefined,
          utm_campaign: p.utm_campaign || undefined,
          referrer: document.referrer || undefined,
        };
      }
      const params = new URLSearchParams(window.location.search);
      return {
        utm_source: params.get('utm_source') || undefined,
        utm_medium: params.get('utm_medium') || undefined,
        utm_campaign: params.get('utm_campaign') || undefined,
        referrer: document.referrer || undefined,
      };
    } catch {
      return {};
    }
  }

  getTelemetryHeaders(): Record<string, string> {
    if (typeof window === 'undefined') return {};
    if (!this.initialized) this.init();
    return {
      'X-VI-Client': '1',
      'X-VI-Session-Id': this.sessionId,
      'X-VI-Anon-Id': this.anonymousId,
      'X-Platform': this.platform,
    };
  }

  track(
    eventName: StandardEventName,
    properties: Record<string, unknown> = {},
    options?: { pageUrl?: string; screenName?: string; immediate?: boolean }
  ): void {
    if (typeof window === 'undefined') return;
    if (!this.initialized) this.init();

    const currentPath = options?.pageUrl || window.location.pathname + window.location.search;
    if (isInternalAdminPath(currentPath)) return;

    this.touchSessionTimestamp();

    const authState = useAuthStore.getState();
    const userId = authState?.user?.id ? Number(authState.user.id) : null;
    const attr = this.getAttribution();

    const payload: StandardizedEventPayload = {
      event_id: generateUuid(),
      event_name: eventName,
      session_id: this.sessionId,
      anonymous_id: this.anonymousId,
      user_id: Number.isFinite(userId) ? userId : null,
      platform: this.platform,
      timestamp: new Date().toISOString(),
      page_url: currentPath.slice(0, 500),
      screen_name: options?.screenName || window.location.pathname.slice(0, 128),
      event_properties: properties,
      application_version: APP_VERSION,
      is_returning: this.isReturning,
      ...attr,
    };

    if (this.queue.length >= MAX_QUEUE_SIZE) {
      this.queue.shift();
    }
    this.queue.push(payload);

    if (options?.immediate || this.queue.length >= MAX_BATCH_SIZE) {
      void this.flush();
    } else if (!this.flushTimer) {
      this.flushTimer = setTimeout(() => {
        this.flushTimer = null;
        void this.flush();
      }, FLUSH_INTERVAL_MS);
    }
  }

  async flush(): Promise<void> {
    if (this.queue.length === 0) return;

    const batch = this.queue.splice(0, MAX_BATCH_SIZE);
    const url = `${API_BASE_URL.replace(/\/$/, '')}/analytics/batch`;
    const token = useAuthStore.getState()?.token;

    try {
      const headers: Record<string, string> = { 'Content-Type': 'application/json' };
      if (token) headers['Authorization'] = `Bearer ${token}`;

      const res = await fetch(url, {
        method: 'POST',
        headers,
        body: JSON.stringify({ events: batch }),
        keepalive: true,
      });

      if (!res.ok) {
        throw new Error(`HTTP ${res.status}`);
      }
      this.retryAttempt = 0;

      if (this.queue.length > 0) {
        void this.flush();
      }
    } catch {
      // Graceful degradation: retry up to 3 times with backoff, then drop silently
      if (this.retryAttempt < 3) {
        this.retryAttempt += 1;
        this.queue.unshift(...batch);
        const backoff = Math.min(30000, 2000 * Math.pow(2, this.retryAttempt));
        if (!this.flushTimer) {
          this.flushTimer = setTimeout(() => {
            this.flushTimer = null;
            void this.flush();
          }, backoff);
        }
      }
    }
  }

  private flushBeacon(includeSessionEnd: boolean): void {
    if (typeof window === 'undefined') return;
    if (includeSessionEnd && !isInternalAdminPath(window.location.pathname)) {
      this.queue.push({
        event_id: generateUuid(),
        event_name: 'session_end',
        session_id: this.sessionId,
        anonymous_id: this.anonymousId,
        user_id: null,
        platform: this.platform,
        timestamp: new Date().toISOString(),
        page_url: window.location.pathname.slice(0, 500),
        screen_name: window.location.pathname.slice(0, 128),
        event_properties: {},
        application_version: APP_VERSION,
        is_returning: this.isReturning,
      });
    }
    if (this.queue.length === 0) return;

    const batch = this.queue.splice(0, MAX_BATCH_SIZE);
    const url = `${API_BASE_URL.replace(/\/$/, '')}/analytics/batch`;
    try {
      const blob = new Blob([JSON.stringify({ events: batch })], { type: 'application/json' });
      navigator.sendBeacon?.(url, blob);
    } catch {
      // Silently ignore on unload
    }
  }

  private setupLifecycleListeners(): void {
    document.addEventListener('visibilitychange', () => {
      if (document.visibilityState === 'hidden') {
        this.flushBeacon(false);
      }
    });
    window.addEventListener('pagehide', () => {
      this.flushBeacon(true);
    });
  }

  private setupErrorListeners(): void {
    window.addEventListener('error', (event) => {
      this.track('frontend_error', {
        error_type: 'window_error',
        message: String(event.message || 'Unknown error').slice(0, 200),
      });
    });
    window.addEventListener('unhandledrejection', (event) => {
      this.track('frontend_error', {
        error_type: 'unhandled_rejection',
        message: String((event.reason as any)?.message || event.reason || 'Promise rejected').slice(0, 200),
      });
    });
  }
}

export const visitorIntelligence = new VisitorIntelligenceClient();
