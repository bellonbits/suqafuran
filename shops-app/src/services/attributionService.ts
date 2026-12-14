import api from './api';

export type ContactChannel = 'internal_message' | 'whatsapp' | 'phone';
export type BuyerFollowUpOutcome = 'purchased' | 'not_purchased' | 'negotiating' | 'prefer_not_to_disclose';

export interface BuyerFollowUpItem {
  lead_id: number;
  lead_uid: string;
  product_id: number;
  product_title: string;
  product_image?: string | null;
  asking_price?: number | null;
  currency: string;
  seller_name: string;
  contact_channel: ContactChannel;
  contacted_at: string;
  seller_reported_sold: boolean;
}

export interface SellerLeadItem {
  id: number;
  lead_uid: string;
  product_id: number;
  product_title: string;
  buyer_label: string;
  contact_channel: ContactChannel;
  lead_status: string;
  created_at: string;
}

export interface SellerAttributionInsights {
  total_leads: number;
  channels: {
    internal_message: number;
    whatsapp: number;
    phone: number;
  };
  seller_reported_sales: number;
  mutually_confirmed_sales: number;
  seller_reporting_rate: number;
  verified_transaction_value: number;
  reported_transaction_value: number;
  reliability_tier: string;
  promo_eligible: boolean;
}

export interface AdminAttributionDashboardData {
  window_days: number;
  metrics: {
    unique_leads: number;
    product_contact_clicks: number;
    internal_messages: number;
    whatsapp_clicks: number;
    phone_clicks: number;
    seller_reported_sales: number;
    buyer_reported_sales: number;
    mutually_confirmed_sales: number;
    disputed_sales: number;
    unverified_outcomes: number;
    cancelled_sales: number;
    verified_transaction_value: number;
    reported_transaction_value: number;
    estimated_transaction_value: number;
    seller_reporting_rate: number;
    lead_to_reported_sale_conversion: number;
    lead_to_confirmed_sale_conversion: number;
  };
  recent_attributions: Array<{
    id: number;
    attribution_uid: string;
    product_id: number;
    product_title: string;
    seller_name: string;
    origin: string;
    asking_price?: number | null;
    seller_reported_price?: number | null;
    currency: string;
    seller_outcome?: string | null;
    buyer_outcome?: string | null;
    classification: string;
    created_at: string;
  }>;
  anomalies: Array<{
    id: number;
    attribution_id?: number | null;
    seller_id: number;
    buyer_id?: number | null;
    anomaly_type: string;
    severity: string;
    description: string;
    status: string;
    resolution_notes?: string | null;
    created_at: string;
  }>;
  audit_logs: Array<{
    id: number;
    attribution_id: number;
    actor_role: string;
    action: string;
    previous_state?: string | null;
    new_state?: string | null;
    details?: string | null;
    created_at: string;
  }>;
}

function getSessionId(): string {
  if (typeof window === 'undefined') return 'ssr';
  try {
    let sid = sessionStorage.getItem('sqf_attribution_sid');
    if (!sid) {
      sid = `sess_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 8)}`;
      sessionStorage.setItem('sqf_attribution_sid', sid);
    }
    return sid;
  } catch {
    return 'anon';
  }
}

function getReferralSource(): string {
  if (typeof window === 'undefined') return 'direct';
  try {
    const ref = document.referrer;
    if (ref) {
      const url = new URL(ref);
      if (url.hostname === window.location.hostname) {
        if (url.pathname.startsWith('/search')) return 'search';
        if (url.pathname.startsWith('/shop')) return 'shop_page';
        if (url.pathname === '/') return 'homepage';
        return 'internal';
      }
      return url.hostname;
    }
  } catch {}
  return 'direct';
}

export const attributionService = {
  async trackLead(params: {
    product_id: number;
    seller_id?: number;
    contact_channel: ContactChannel;
    referral_source?: string;
  }) {
    try {
      const res = await api.post('/attribution/leads', {
        product_id: params.product_id,
        seller_id: params.seller_id,
        contact_channel: params.contact_channel,
        referral_source: params.referral_source || getReferralSource(),
        session_id: getSessionId(),
      });
      return res.data;
    } catch {
      return null;
    }
  },

  async getBuyerFollowUps(): Promise<{ opted_out: boolean; follow_ups: BuyerFollowUpItem[] }> {
    const res = await api.get('/attribution/buyer/follow-ups');
    return res.data;
  },

  async submitBuyerFollowUp(leadId: number, outcome: BuyerFollowUpOutcome, notes?: string) {
    const res = await api.post(`/attribution/buyer/follow-ups/${leadId}`, { outcome, notes });
    return res.data;
  },

  async getFollowUpPreferences(): Promise<{ allow_follow_ups: boolean }> {
    const res = await api.get('/attribution/buyer/preferences');
    return res.data;
  },

  async updateFollowUpPreferences(allow_follow_ups: boolean): Promise<{ allow_follow_ups: boolean }> {
    const res = await api.put('/attribution/buyer/preferences', { allow_follow_ups });
    return res.data;
  },

  async getSellerLeads(productId?: number): Promise<{ leads: SellerLeadItem[] }> {
    const res = await api.get('/attribution/seller/leads', {
      params: productId ? { product_id: productId } : undefined,
    });
    return res.data;
  },

  async reportSale(payload: {
    product_id: number;
    origin: 'suqafuran' | 'external';
    final_price?: number;
    lead_id?: number;
    mark_listing_sold?: boolean;
    notes?: string;
  }) {
    const res = await api.post('/attribution/seller/report-sale', payload);
    return res.data;
  },

  async getSellerInsights(): Promise<SellerAttributionInsights> {
    const res = await api.get('/attribution/seller/insights');
    return res.data;
  },

  async getAdminDashboard(days = 30): Promise<AdminAttributionDashboardData> {
    const res = await api.get('/attribution/admin/dashboard', { params: { days } });
    return res.data;
  },

  async reviewAnomaly(flagId: number, status: 'dismissed' | 'confirmed_fraud', resolution_notes?: string) {
    const res = await api.patch(`/attribution/admin/anomalies/${flagId}`, {
      status,
      resolution_notes,
    });
    return res.data;
  },

  async dispatchFollowUps() {
    const res = await api.post('/attribution/follow-ups/dispatch');
    return res.data;
  },
};
