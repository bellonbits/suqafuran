# Suqafuran — Marketing Dash (Grafana Business Growth Suite)

## Overview
This folder provisions the **`marketing dash`** folder in Grafana (`folder: 'marketing dash'`, `folderUid: 'marketing-dash'`) via `monitoring/grafana/provisioning/dashboards/dashboards.yml`.

## Dashboards Included
| No. | File | Purpose |
|---|---|---|
| 01 | `01-executive-growth-overview.json` | Default management overview (Acquisition, Seller/Buyer Growth, KES GMV, CAC, ROAS) |
| 02 | `02-real-time-visitor-intelligence.json` | Live anonymized sessions, bot/internal-test isolation, city matrix |
| 03 | `03-marketing-campaign-attribution.json` | First-touch/last-touch attribution, UTMs, campaign budgets & spend |
| 04 | `04-registration-authentication.json` | Sign-up funnel and OTP lifecycle |
| 05 | `05-seller-acquisition-activation.json` | Seller activation (`shop setup + >=1 approved active listing`) & drill-down |
| 06 | `06-buyer-behaviour-conversion.json` | Search, zero-result gaps, views, enquiries, cart/checkout/orders |
| 07 | `07-transactions-revenue.json` | Authoritative `Order` & `MobileTransaction` KES revenue + separate external sales |
| 08 | `08-customer-retention-churn.json` | DAU/WAU/MAU, returning visitors, 7/14/30d inactivity, deactivations |
| 09 | `09-communication-messaging.json` | Email (Resend/SMTP), messaging metadata, WhatsApp unconfigured indicator |
| 10 | `10-platform-infrastructure-health.json` | API uptime, latency, 5xx rate, Redis, PostgreSQL connections |
| 11 | `11-scheduled-reports-alerts.json` | 07:00, 12:00, 17:00 EAT reports & critical alert log |

## Database & Migration Changes
- Migration: `backend/migrations/012_marketing_dash_growth_analytics.sql`
- Extended `analytics_session` with `utm_content`, `utm_term`, `campaign_id`, `first_touch_*`, `last_touch_*`, `is_bot`, `is_suspicious`.
- Added `analytics_marketing_campaign`, `analytics_campaign_spend`, `analytics_attribution_touch`, `analytics_account_deactivation`, `analytics_audit_log`.

## New Events & Ownership
- Frontend SDK (`src/services/visitorAnalytics.ts`, wired in `src/App.tsx`): `page_view`, first/last-touch UTM capture respecting `cookieConsent`.
- Backend schemas (`backend/app/modules/analytics/schemas.py`): `search_result_click`, `seller_profile_view`, `enquiry_initiated`, `checkout_abandoned`, `product_approved`, `product_rejected`, `account_deactivated`, `account_reactivated`.

## API Endpoints (`/api/v1/analytics/growth/*`)
- `GET /growth/overview` (Admin)
- `GET /growth/attribution` (Admin)
- `POST /growth/campaigns` (Admin)
- `POST /growth/campaigns/{campaign_id}/spend` (Admin)
- `GET /growth/sellers/activation` (Admin)
- `GET /growth/sellers/drilldown` (Identity Admin — audit-logged to `analytics_audit_log`)
- `GET /growth/buyer-funnel` (Admin)
- `GET /growth/transactions` (Admin)
- `GET /growth/retention` (Admin)
- `GET /growth/liquidity` (Admin)
- `GET /growth/traffic-quality` (Admin)

## Scheduled Reports & Alerts
- Automated EAT reports run at `07:00`, `12:00`, and `17:00 Africa/Nairobi` via Celery Beat (`dispatch_scheduled_intelligence_reports`) with same-day catch-up and per-day deduplication.
- Grafana alerts are provisioned in `monitoring/grafana/provisioning/alerting/suqafuran-alerts.yml` (including product approval backlog, campaign budget overrun, failed mobile transaction spikes, and Celery failures).

## Metrics Requiring Future External Integrations
- **WhatsApp Business API**: No WhatsApp provider is configured; `09-communication-messaging.json` and `/growth/overview` explicitly display `Unavailable (Not Configured)` rather than fabricated numbers.
- **Automated Ad Spend Sync (Meta / Google / TikTok Ads APIs)**: Until API credentials are connected, expenditure is imported via `POST /api/v1/analytics/growth/campaigns/{campaign_id}/spend` (`source_type: manual_import`). Cost metrics and ROAS return `Unavailable` (`null`) whenever spend data is absent.

## Deployment & Testing
1. Apply migration `backend/migrations/012_marketing_dash_growth_analytics.sql` on PostgreSQL.
2. Restart `backend`, `celery-worker`, `celery-beat`, and `grafana` containers.
3. Run tests:
   `TESTING=true ENVIRONMENT=test PYTHONPATH=backend backend/.venv/bin/python -m unittest -v backend/tests/test_marketing_dash.py backend/tests/test_visitor_intelligence.py`
