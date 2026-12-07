import { Capacitor } from '@capacitor/core';
import { getConsent } from '../utils/cookieConsent';

const FIRST_TOUCH_KEY = 'suqafuran_first_touch_v1';
const LAST_TOUCH_KEY = 'suqafuran_last_touch_v1';
const ANON_ID_KEY = 'suqafuran_anon_id_v1';
const SESSION_ID_KEY = 'suqafuran_session_id_v1';

export interface AttributionTouch {
  utm_source?: string;
  utm_medium?: string;
  utm_campaign?: string;
  utm_content?: string;
  utm_term?: string;
  campaign_id?: string;
  referrer?: string;
  landing_page?: string;
}

function makeUuid(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  return 'sqf-' + Math.random().toString(36).slice(2) + '-' + Date.now().toString(36);
}

function getPlatform(): 'web' | 'android' | 'ios' {
  try {
    const p = Capacitor.getPlatform();
    if (p === 'android') return 'android';
    if (p === 'ios') return 'ios';
  } catch {
    // web fallback
  }
  return 'web';
}

function getAnonymousId(): string {
  if (getConsent() === 'rejected') {
    return 'optout_' + makeUuid().slice(0, 12);
  }
  try {
    let existing = localStorage.getItem(ANON_ID_KEY);
    if (!existing) {
      existing = makeUuid();
      localStorage.setItem(ANON_ID_KEY, existing);
    }
    return existing;
  } catch {
    return makeUuid();
  }
}

function getSessionId(): string {
  try {
    let existing = sessionStorage.getItem(SESSION_ID_KEY);
    if (!existing) {
      existing = makeUuid();
      sessionStorage.setItem(SESSION_ID_KEY, existing);
    }
    return existing;
  } catch {
    return makeUuid();
  }
}

export function captureUtmAttribution(pathname: string, search: string): {
  firstTouch: AttributionTouch;
  lastTouch: AttributionTouch;
} {
  const params = new URLSearchParams(search || '');
  const current: AttributionTouch = {
    utm_source: params.get('utm_source') || undefined,
    utm_medium: params.get('utm_medium') || undefined,
    utm_campaign: params.get('utm_campaign') || undefined,
    utm_content: params.get('utm_content') || undefined,
    utm_term: params.get('utm_term') || undefined,
    campaign_id: params.get('campaign_id') || params.get('utm_campaign') || undefined,
    referrer: typeof document !== 'undefined' && document.referrer ? document.referrer.slice(0, 500) : undefined,
    landing_page: `${pathname}${search || ''}`.slice(0, 500),
  };

  if (getConsent() === 'rejected') {
    return { firstTouch: current, lastTouch: current };
  }

  let firstTouch: AttributionTouch = current;
  let lastTouch: AttributionTouch = current;

  try {
    const rawFirst = localStorage.getItem(FIRST_TOUCH_KEY);
    if (rawFirst) {
      firstTouch = JSON.parse(rawFirst);
    } else {
      localStorage.setItem(FIRST_TOUCH_KEY, JSON.stringify(current));
    }

    const hasCampaignSignal = Boolean(
      current.utm_source || current.utm_medium || current.utm_campaign || current.referrer
    );
    const rawLast = localStorage.getItem(LAST_TOUCH_KEY);
    if (hasCampaignSignal || !rawLast) {
      localStorage.setItem(LAST_TOUCH_KEY, JSON.stringify(current));
      lastTouch = current;
    } else {
      lastTouch = JSON.parse(rawLast);
    }
  } catch {
    // ignore storage errors
  }

  return { firstTouch, lastTouch };
}

export function trackVisitorEvent(
  eventName: string,
  eventProperties: Record<string, unknown> = {},
  pageUrl?: string
): void {
  if (typeof window === 'undefined') return;
  if (getConsent() === 'rejected') return;

  const pathname = window.location.pathname || '/';
  const search = window.location.search || '';
  if (pathname.startsWith('/admin') || pathname.startsWith('/agent')) return;

  const { firstTouch, lastTouch } = captureUtmAttribution(pathname, search);
  const apiBase = (import.meta as any).env?.VITE_API_URL || '/api/v1';
  const endpoint = `${String(apiBase).replace(/\/$/, '')}/analytics/events`;

  const payload = {
    event_id: makeUuid(),
    event_name: eventName,
    session_id: getSessionId(),
    anonymous_id: getAnonymousId(),
    platform: getPlatform(),
    page_url: (pageUrl || `${pathname}${search}`).slice(0, 500),
    event_properties: eventProperties,
    utm_source: lastTouch.utm_source || firstTouch.utm_source,
    utm_medium: lastTouch.utm_medium || firstTouch.utm_medium,
    utm_campaign: lastTouch.utm_campaign || firstTouch.utm_campaign,
    utm_content: lastTouch.utm_content || firstTouch.utm_content,
    utm_term: lastTouch.utm_term || firstTouch.utm_term,
    campaign_id: lastTouch.campaign_id || firstTouch.campaign_id,
    first_touch_source: firstTouch.utm_source,
    first_touch_medium: firstTouch.utm_medium,
    first_touch_campaign: firstTouch.utm_campaign,
    last_touch_source: lastTouch.utm_source,
    last_touch_medium: lastTouch.utm_medium,
    last_touch_campaign: lastTouch.utm_campaign,
    referrer: lastTouch.referrer || firstTouch.referrer,
  };

  try {
    const token = localStorage.getItem('token') || localStorage.getItem('access_token');
    const headers: Record<string, string> = { 'Content-Type': 'application/json' };
    if (token) headers.Authorization = `Bearer ${token}`;
    fetch(endpoint, {
      method: 'POST',
      headers,
      body: JSON.stringify(payload),
      keepalive: true,
    }).catch(() => {});
  } catch {
    // non-blocking telemetry
  }
}

export function trackPageView(pathname: string, search: string): void {
  trackVisitorEvent('page_view', { path: pathname }, `${pathname}${search || ''}`);
}
