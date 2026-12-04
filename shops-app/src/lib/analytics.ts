/**
 * Unified Analytics Wrapper (Mixpanel + Google Tag Manager / GA4)
 *
 * Directs business events to both Mixpanel (retention/funnels) and
 * Google Tag Manager (GA4 E-commerce, traffic analysis, Looker Studio).
 * Strictly complies with GA4 PII restrictions (no emails, phone numbers, or chat messages).
 */

import { pushDataLayer } from './gtm';
import { visitorIntelligence, type StandardEventName } from './visitorIntelligence';
export * from './gtm';

type MixpanelLike = {
  identify: (id: string) => void;
  reset: () => void;
  track: (event: string, props?: Record<string, unknown>) => void;
  register: (props: Record<string, unknown>) => void;
  people: {
    set: (props: Record<string, unknown>) => void;
    track_charge: (amount: number, props?: Record<string, unknown>) => void;
  };
};

function getMixpanel(): MixpanelLike | null {
  if (typeof window === 'undefined') return null;
  const mp = (window as any).mixpanel;
  if (!mp || typeof mp.track !== 'function') return null;
  return mp;
}

export function identifyUser(user: {
  id: number | string;
  full_name?: string;
  email?: string;
  phone?: string;
  role?: string;
}) {
  const mp = getMixpanel();
  if (mp) {
    mp.identify(String(user.id));
    mp.people.set({
      $name: user.full_name,
      $email: user.email,
      phone: user.phone,
      role: user.role,
    });
  }

  // Push pseudonymous ID and role to GTM dataLayer (strictly NO PII to GA4)
  pushDataLayer({
    event: 'user_identified',
    user_id: String(user.id),
    user_role: user.role || 'user',
  });
}

export function resetAnalytics() {
  getMixpanel()?.reset();
  pushDataLayer({
    event: 'user_logout',
    user_id: undefined,
  });
}

const VI_EVENT_ALIASES: Record<string, StandardEventName> = {
  page_view: 'page_view',
  view_category: 'view_category',
  search: 'search',
  view_item: 'view_item',
  listing_viewed: 'listing_viewed',
  favorite_item: 'favorite_item',
  share_item: 'share_item',
  contact_seller: 'contact_seller',
  add_to_cart: 'add_to_cart',
  begin_checkout: 'begin_checkout',
  purchase: 'purchase',
  sign_up_started: 'sign_up_started',
  sign_up_completed: 'sign_up_completed',
  login: 'login',
  shop_created: 'shop_created',
  listing_created: 'listing_created',
  listing_published: 'listing_published',
};

export function trackEvent(event: string, props?: Record<string, unknown>) {
  getMixpanel()?.track(event, props);
  pushDataLayer({
    event,
    ...props,
  });
  const mapped = VI_EVENT_ALIASES[event.toLowerCase()];
  if (mapped) {
    visitorIntelligence.track(mapped, props || {});
  }
}

/**
 * Records a real sale against the current user's profile via Mixpanel's
 * revenue API.
 */
export function trackCharge(amount: number, props?: Record<string, unknown>) {
  getMixpanel()?.people.track_charge(amount, props);
}

/**
 * First-touch acquisition channel, captured once per session.
 * Works independently of Mixpanel load timing so GA4/GTM and sessionStorage
 * always receive UTM and referrer attribution.
 */
export function captureAcquisitionChannel() {
  if (typeof window === 'undefined') return;

  const STORAGE_KEY = 'suqafuran_acquisition_channel';
  const params = new URLSearchParams(window.location.search);
  const utmSource = params.get('utm_source');
  const utmMedium = params.get('utm_medium');
  const utmCampaign = params.get('utm_campaign');

  let existing: Record<string, string | undefined> | null = null;
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY);
    if (raw) existing = JSON.parse(raw);
  } catch {
    // Ignore storage parse error
  }

  // Only overwrite stored first-touch attribution if explicit UTMs are present
  if (existing && !utmSource) {
    const mp = getMixpanel();
    if (mp) {
      mp.register(existing);
    }
    return;
  }

  let channel = utmSource || 'direct';
  if (!utmSource && typeof document !== 'undefined' && document.referrer) {
    try {
      const referrerHost = new URL(document.referrer).hostname;
      if (referrerHost && referrerHost !== window.location.hostname) {
        channel = referrerHost;
      }
    } catch {
      // Malformed referrer -- fall back to "direct" already set above.
    }
  }

  const attribution = {
    acquisition_channel: channel,
    utm_source: utmSource || undefined,
    utm_medium: utmMedium || undefined,
    utm_campaign: utmCampaign || undefined,
  };

  try {
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(attribution));
  } catch {
    // Ignore storage write error
  }

  const mp = getMixpanel();
  if (mp) {
    mp.register(attribution);
  }

  // Push to GTM dataLayer only (avoid firing extra gtag event before initial page_view)
  pushDataLayer(
    {
      event: 'acquisition_channel_set',
      ...attribution,
    },
    { skipGtag: true }
  );
}
