# Suqafuran Real-Time Visitor Intelligence & Grafana Monitoring — Operational Runbook

## 1. Architecture Overview

Suqafuran's Visitor Intelligence and Infrastructure Observability stack provides real-time operational visibility across **Web**, **Android**, and **iOS** (Capacitor) while preserving all existing analytics integrations (**GA4 `G-G4CJHXZ34Y`**, **GTM `GTM-PGPLCDG6`**, **Mixpanel**, and existing `/api/v1/analytics/*` endpoints).

```text
Web / Android / iOS (shops-app + Capacitor)
  ├── Existing GA4 (G-G4CJHXZ34Y) & GTM (GTM-PGPLCDG6) — preserved intact
  └── Visitor Intelligence SDK (shops-app/src/lib/visitorIntelligence.ts)
        │  batched POST /api/v1/analytics/batch (+ sendBeacon on unload)
        ▼
NGINX + Cloudflare Edge (injects trusted CF-Ray, CF-Connecting-IP, CF-IPCountry, CF-IPCity)
        │
        ▼
FastAPI Backend (backend/app/modules/analytics/)
  ├── Strict Pydantic v2 validation + recursive PII scrubbing
  ├── Trusted Cloudflare GeoIP + UA/Bot parser + Traffic channel classifier
  ├── Non-blocking BackgroundTasks persistence:
  │     ├── Redis (5-min active window ZSETs, 24h event_id dedup, live feed & Pub/Sub WS)
  │     └── Managed PostgreSQL (analytics_session, visitor_analytics_event,
  │                             analytics_search_log, analytics_daily_summary)
  └── Prometheus /metrics (visitor, search, funnel, verification, frontend errors, API latency)
        │
        ▼
Celery Beat & Worker (backend/app/tasks/analytics_tasks.py)
  ├── Every 60s: refresh_live_visitor_metrics (updates Prometheus gauges)
  ├── Hourly:    aggregate_daily_visitor_analytics (rolls up analytics_daily_summary)
  └── 03:00 UTC: cleanup_expired_analytics_data (enforces retention policy)
        │
        ▼
Observability Stack (DigitalOcean kaalay — bound to 127.0.0.1)
  ├── Prometheus (127.0.0.1:9090) ← scrapes backend:8000, node-exporter:9100, redis-exporter:9121
  ├── Jaeger (jaeger:16686)       ← existing OTLP :4317 distributed tracing
  └── Grafana (127.0.0.1:3001)    ← 7 provisioned dashboards + 11 managed alert rules
        (Optional LGTM overlay: docker-compose.monitoring.yml adds Loki, Tempo, Alloy, Postgres Exporter)
```

---

## 2. Server Resource & PostgreSQL Connection Constraints

Production runs on DigitalOcean (`kaalay`, `165.22.13.173`, 76.45 GB disk) backed by **DigitalOcean Managed PostgreSQL (`max_connections = 25` total across all containers)**:

- **Grafana PostgreSQL datasource** (`monitoring/grafana/provisioning/datasources/datasources.yml`) is strictly capped at `maxOpenConns: 2`, `maxIdleConns: 1`, `connMaxLifetime: 300`. Do **not** increase this without upgrading the Managed PostgreSQL plan.
- **Core monitoring stack (`docker-compose.yml`)** adds only lightweight `node-exporter` (~15 MB RAM) and `redis-exporter` (~15 MB RAM) alongside `prometheus` and `grafana`.
- **Extended LGTM stack (`docker-compose.monitoring.yml`)** adds `loki`, `tempo`, `alloy`, and `postgres-exporter` as an opt-in overlay for nodes with >= 4 GB free RAM. Note: `tempo` listens on `:4317` — disable `jaeger` before enabling `docker-compose.monitoring.yml` to avoid an OTLP port conflict.

---

## 3. Environment Variables

Ensure the following variables are present in `.env` on the production server:

| Variable | Default / Example | Description |
|---|---|---|
| `POSTGRES_SERVER` | *(existing)* | Managed PostgreSQL host (passed to both backend and Grafana datasource) |
| `POSTGRES_PORT` | `25060` | Managed PostgreSQL port |
| `POSTGRES_USER` | *(existing)* | PostgreSQL user (consider using a dedicated read-only user for Grafana) |
| `POSTGRES_PASSWORD` | *(existing)* | PostgreSQL password (never committed to Git) |
| `POSTGRES_DB` | `defaultdb` | PostgreSQL database name |
| `POSTGRES_SSLMODE` | `require` | SSL mode for Grafana PostgreSQL datasource (`require` for DO Managed PG) |
| `ANALYTICS_ACTIVE_WINDOW_SECONDS` | `300` | Sliding window (seconds) defining "Currently Active Visitors" in Redis |
| `GRAFANA_ADMIN_USER` | `admin` | Grafana administrator username |
| `GRAFANA_ADMIN_PASSWORD` | *(required — strong random secret)* | Grafana administrator password |
| `REDIS_URL` | `redis://redis:6379/0` | Redis URL used for active sessions, deduplication, and live WS Pub/Sub |
| `RESEND_WEBHOOK_SECRET` | `whsec_...` | Svix signing secret from Resend Dashboard for `POST /api/v1/analytics/webhooks/resend` |
| `GEOIP_DB_PATH` | *(optional)* | Path to local MaxMind GeoLite2 `.mmdb` file for offline city-level IP enrichment |

---

## 4. Database Schema & Migration

Because Alembic has two diverged historical heads in this repository, the Visitor Intelligence schema is applied via **both** a versioned idempotent SQL migration and FastAPI startup auto-DDL (`ensure_visitor_intelligence_schema` in `backend/app/main.py`):

### Tables Created (Migrations `009` + `010`)
1. `analytics_session` — Session metadata, coarse GeoIP, platform/device/OS/browser, `account_type`, `current_activity`, engagement counters (`searches_count`, `products_viewed_count`), acquisition channel/UTM, and `is_test` isolation flag.
2. `visitor_analytics_event` — Standardized idempotent event stream (`event_id` PK) across Web, Android, and iOS, plus non-PII references (`account_type`, `source`, `campaign_id`, `email_event_id`, `message_id`, `conversation_id`, `sender_user_id`, `recipient_user_id`, `delivery_status`). *(Named `visitor_analytics_event` intentionally to avoid colliding with the legacy `subscription_features.py` table `analytics_event`.)*
3. `analytics_search_log` — Dedicated search demand, zero-result/low-result gap tracking, and 15-minute session attribution.
4. `analytics_daily_summary` — Pre-aggregated daily rollups for fast multi-month Grafana queries.
5. `analytics_identity_link` — Consented anonymous-to-authenticated visitor identity link ledger.
6. `analytics_otp_event` — OTP and password-reset lifecycle metadata (strictly zero OTP values or reset tokens).
7. `analytics_email_event` — Transactional & marketing email delivery, bounce, complaint, scanner-filtered measured open/click, and unsubscribe tracking.
8. `analytics_message_event` — Metadata-only messaging activity & conversation relationships (strictly zero private message text or attachment contents).

### Running SQL Migrations Manually (Recommended Before Container Restart)
```bash
psql "postgresql://${POSTGRES_USER}:${POSTGRES_PASSWORD}@${POSTGRES_SERVER}:${POSTGRES_PORT}/${POSTGRES_DB}?sslmode=${POSTGRES_SSLMODE:-require}" \
  -f backend/migrations/009_visitor_intelligence_analytics.sql \
  -f backend/migrations/010_extended_identity_comms_geo.sql
```

---

## 5. Deployment Instructions

### 5.1 Backend & Monitoring Stack (DigitalOcean `kaalay`)
1. Pull latest code on `kaalay` and apply SQL migration `009_visitor_intelligence_analytics.sql`.
2. Verify `POSTGRES_SSLMODE=require` and `GRAFANA_ADMIN_PASSWORD` in `~/suqafuran/.env`.
3. Update NGINX config (`nginx/suqafuran-backend.conf`) to enable the `/api/v1/analytics/live/ws` WebSocket proxy and reload NGINX:
   ```bash
   sudo nginx -t && sudo systemctl reload nginx
   ```
4. Rebuild and restart backend, Celery worker/beat, Prometheus, exporters, and Grafana:
   ```bash
   cd ~/suqafuran
   docker compose up -d --build backend celery-worker celery-beat node-exporter redis-exporter prometheus grafana
   ```
5. Verify services and targets:
   ```bash
   docker compose ps backend celery-worker celery-beat node-exporter redis-exporter prometheus grafana
   ```
6. **Note on Grafana Datasources:** On first deployment with the new `postgres` and `jaeger` datasources, verify `docker compose logs --tail=50 grafana` shows zero provisioning errors. If an older `grafana_data` volume conflicts with updated datasource UIDs, reset only the Grafana SQLite metadata volume (`docker compose stop grafana && docker volume rm suqafuran_grafana_data && docker compose up -d grafana`) — all 7 dashboards and 11 alerts are file-provisioned and will regenerate automatically.

### 5.2 Optional Extended LGTM Stack (Only on >= 4 GB Free RAM Nodes)
```bash
docker compose stop jaeger
docker compose -f docker-compose.yml -f docker-compose.monitoring.yml up -d loki tempo alloy postgres-exporter
```

### 5.3 Frontend Web (cPanel) & Mobile (Android / iOS Capacitor)
1. Build production web bundle:
   ```bash
   cd shops-app && npm run build
   ```
2. Package/upload `shops-app/dist/` to cPanel (`public_html`).
3. Sync Capacitor native apps and rebuild release binaries:
   ```bash
   cd shops-app
   npx cap sync android
   npx cap sync ios
   ```

### 5.4 Secure Admin Access to Grafana (Cloudflare Tunnel or SSH Tunnel)
Grafana (`127.0.0.1:3001`) and Prometheus (`127.0.0.1:9090`) are intentionally bound to loopback only — never expose them directly on public ports.

#### Multi-Admin Browser Access via Cloudflare Tunnel (`https://monitor.suqafuran.com`)
1. In **Cloudflare Zero Trust → Networks → Tunnels**, create a Cloudflared tunnel (`suqafuran-monitoring`), copy the tunnel token, and add a Public Hostname:
   - Subdomain: `monitor`, Domain: `suqafuran.com`
   - Service: `HTTP` → `grafana:3000`
2. In **Cloudflare Zero Trust → Access → Applications**, create a **Self-hosted** application for `monitor.suqafuran.com` with an **Allow** policy restricted to your authorized admin email addresses.
3. Add `CLOUDFLARE_TUNNEL_TOKEN=<token>` and a strong `GRAFANA_ADMIN_PASSWORD` to `~/suqafuran/.env`, then start the tunnel:
   ```bash
   docker compose --profile tunnel up -d cloudflared grafana
   ```
4. Inside Grafana (**Administration → Users and access → Users**), create an individual account (`Viewer` or `Admin`) for each administrator.

#### Direct SSH Tunnel (Fallback / Prometheus Access)

```bash
ssh -i ~/.ssh/id_rsa -L 9090:127.0.0.1:9090 -L 3001:127.0.0.1:3001 root@165.22.13.173
```
Then open:
- **Grafana:** http://localhost:3001
- **Prometheus:** http://localhost:9090

---

## 6. Provisioned Grafana Dashboards (7-Dashboard Suite)

All dashboards are provisioned under `monitoring/grafana/provisioning/dashboards/json/` and automatically filter `is_test = FALSE` so synthetic test probes never pollute production views.

| # | Dashboard Title | UID | Primary Data Sources | Key Capabilities |
|---|---|---|---|---|
| 01 | **Suqafuran 01 — Live Operations** | `sqf-01-live-ops` | Prometheus + PostgreSQL | Active visitors/sessions (5-min window), platform split (Web/Android/iOS), live events/min, live search rate, live zero-result searches, active countries, anonymized live event stream |
| 02 | **Suqafuran 02 — Geographic Intelligence** | `sqf-02-geo-intel` | PostgreSQL | Interactive `geomap` of visitor hotspots, top countries, top cities, dedicated Kenya city/county breakdown, registration conversion by country, hourly traffic trend by country |
| 03 | **Suqafuran 03 — Search Intelligence** | `sqf-03-search-intel` | PostgreSQL | Total/unique/zero-result/low-result searches, search→product view % and search→seller contact %, top search terms, **Zero-Result Inventory Gap Report**, hourly search vs zero-result trend, search demand by category & location |
| 04 | **Suqafuran 04 — Customer Journey** | `sqf-04-customer-journey` | PostgreSQL + Prometheus | Visitor-to-signup funnel, 9-stage registration & OTP verification funnel with drop-off visibility, OTP verification outcome rates, platform comparison (Web/Android/iOS), buyer→seller conversion funnel |
| 05 | **Suqafuran 05 — Marketplace Performance** | `sqf-05-marketplace` | PostgreSQL | Product views, favourites, seller contacts, published listings, top viewed listings, high-views/low-engagement listings, top categories, top active shops/sellers, seller activation rate & time-to-first-listing, demand by location |
| 06 | **Suqafuran 06 — Acquisition & Retention** | `sqf-06-acquisition-retention` | PostgreSQL | Traffic channel breakdown (direct/organic/paid/social/referral/campaign), UTM campaign performance, top external referrers, daily new vs returning visitors, weekly retention cohorts |
| 07 | **Suqafuran 07 — Technical Monitoring** | `sqf-07-technical-monitoring` | Prometheus + PostgreSQL + Jaeger | API availability, req/sec, 5xx error rate, p50/p95/p99 latency, frontend runtime errors, host CPU/RAM/disk (`node-exporter`), Redis memory/hit-rate/connections (`redis-exporter`), PostgreSQL connection pool vs 25-connection limit, Celery worker task failures, slow API endpoints |
| 08 | **Suqafuran 08 — Registered Visitor Intelligence** | `sqf-08-registered-visitors` | Prometheus + PostgreSQL | Live registered vs anonymous visitors, filterable visitor table with DB full names, buyer/seller engagement, geographic breakdown, consented identity-linking history |
| 09 | **Suqafuran 09 — Authentication, OTP & Password Reset Intelligence** | `sqf-09-auth-otp-reset` | PostgreSQL | OTP requested/generated/dispatched/confirmed-delivered/failed/verified/expired/resent by purpose/provider/geo, password reset tracking, suspicious reset flags (zero OTPs or reset tokens) |
| 10 | **Suqafuran 10 — Email & Campaign Intelligence** | `sqf-10-email-campaigns` | PostgreSQL | Transactional email by category & provider (Resend/Brevo/SMTP), marketing campaigns, bounce/complaint/unsubscribe tracking, scanner-filtered measured opens & clicks, restricted recipient engagement report |
| 11 | **Suqafuran 11 — Messaging Intelligence** | `sqf-11-messaging` | PostgreSQL | Metadata-only messaging volume, active senders/recipients, buyer↔seller relationships with registered names, delivery/read status, response times, city/platform activity (zero private message text) |
| 12 | **Suqafuran 12 — City Intelligence** | `sqf-12-city-intel` | PostgreSQL | Interactive city-level map, dynamic Kenyan & global city resolution (with explicit `Unknown City` fallback), live/registered/anonymous visitors, searches, popular products, conversion, seller activity, messaging & campaign engagement by city |

---

## 7. API Endpoints Reference

| Method & Path | Auth | Rate Limit | Purpose |
|---|---|---|---|
| `POST /api/v1/analytics/events` | Public / Optional JWT | `120/min` | Single standardized event ingestion |
| `POST /api/v1/analytics/batch` | Public / Optional JWT | `60/min` (max 50/batch) | Batched idempotent event ingestion |
| `GET /api/v1/analytics/live` | Admin JWT | — | Live active visitors, platform/country breakdown & anonymized feed |
| `WS /api/v1/analytics/live/ws?token=...` | Admin JWT | — | Real-time anonymized visitor activity WebSocket stream |
| `GET /api/v1/analytics/overview` | Admin JWT | — | Sessions, unique/new/returning/registered visitors, platforms, devices |
| `GET /api/v1/analytics/geo` | Admin JWT | — | Countries, cities, Kenya breakdown, country registration conversion |
| `GET /api/v1/analytics/searches` | Admin JWT | — | Top queries, zero-result inventory gaps, search attribution & geo demand |
| `GET /api/v1/analytics/funnel` | Admin JWT | — | Visitor journey, 9-stage registration funnel, verification failures, seller funnel |
| `GET /api/v1/analytics/products` | Admin JWT | — | Top listings, categories, high-views/low-engagement, demand by location |
| `GET /api/v1/analytics/sellers` | Admin JWT | — | Top active shops, daily new listings trend, seller activation speed |
| `GET /api/v1/analytics/acquisition` | Admin JWT | — | Traffic channels, UTM campaigns, external referrers |
| `GET /api/v1/analytics/retention` | Admin JWT | — | Daily new vs returning split and weekly visitor retention cohorts |
| `DELETE /api/v1/analytics/privacy/user/{user_id}` | Admin JWT (+ AuditLog) | — | Unlinks `user_id` across all analytics tables on account deletion (GDPR / Kenya DPA) |
| `GET /api/v1/analytics/visitors/live` | Identity Admin (+ AuditLog) | — | Filterable live visitor table with DB registered names & anonymous visitors |
| `GET /api/v1/analytics/visitors/{visitor_key}/profile` | Identity Admin (+ AuditLog) | — | Authorized visitor activity profile (by `user_id` or `anonymous_id`) |
| `GET /api/v1/analytics/otp` | Security Admin (+ AuditLog) | — | OTP lifecycle, provider delivery, latency & failure breakdown (zero OTP codes) |
| `GET /api/v1/analytics/password-resets` | Security Admin (+ AuditLog) | — | Password reset analytics & suspicious activity flags (zero tokens) |
| `GET /api/v1/analytics/emails/transactional` | Comms Admin (+ AuditLog) | — | Transactional email delivery & scanner-filtered engagement by category/provider |
| `GET /api/v1/analytics/emails/campaigns` | Comms Admin (+ AuditLog) | — | Marketing campaign performance & restricted recipient engagement report |
| `POST /api/v1/analytics/webhooks/resend` | Svix HMAC-SHA256 | — | Verified, deduplicated Resend delivery/bounce/complaint/open/click webhook receiver |
| `GET /api/v1/analytics/messaging` | Comms Admin (+ AuditLog) | — | Metadata-only messaging analytics & buyer↔seller relationships (zero content) |
| `GET /api/v1/analytics/messaging/conversations/{id}` | Comms Admin (+ AuditLog) | — | Metadata-only conversation activity timeline (zero private message text) |
| `GET /api/v1/analytics/cities` | Admin JWT | — | City-level geographic intelligence across all 10 business & engagement dimensions |

---

## 8. Privacy, Security & Data Retention

- **Zero PII Collection:** `AnalyticsEventIn` drops sensitive keys (`password`, `otp`, `pin`, `token`, `authorization`, `cookie`, `email`, `phone`, `mobile`, `message_body`, `chat_text`, `credit_card`, `cvv`, `ssn`, `national_id`), redacts inline email/phone patterns in strings, and strips sensitive query parameters from `page_url`.
- **Coarse Geolocation Only:** Cloudflare coordinates are rounded to 2 decimal places (~1.1 km precision). Arbitrary client-supplied geo headers are never trusted unless `CF-Ray` + `CF-Connecting-IP` arrive via the private local NGINX/Docker socket.
- **Role-Based Access Control:** All read/reporting endpoints require `is_active=True` and `is_admin=True`. Mutating privacy calls write an entry to `AuditLog`.
- **Automated Retention Policy (`backend/app/modules/analytics/aggregation.py`):**
  - `visitor_analytics_event`: **90 days**
  - `analytics_search_log`: **180 days**
  - `analytics_session`: **180 days**
  - `analytics_daily_summary`: **730 days (2 years)**
- **User Account Deletion:** Invoke `DELETE /api/v1/analytics/privacy/user/{user_id}` (or `analytics_repository.anonymize_user_records(db, user_id)`) to unlink `user_id` across all Visitor Intelligence tables while preserving aggregate counts.

---

## 9. Alerting Rules

- **Prometheus (`monitoring/prometheus/alerts.yml`)**: 14 alert rules spanning infrastructure (`BackendAPIDown`, `HighAPIErrorRate5xx`, `HighAPILatencyP95`, `PostgreSQLConnectionPoolNearLimit`, `RedisDown`, `RedisHighMemoryUsage`, `HostHighMemoryUsage`, `HostDiskSpaceLow`, `CeleryTaskFailures`) and business/conversion (`SignupEndpointErrors`, `VerificationFailureSpike`, `ZeroResultSearchSpike`, `FrontendErrorSpike`, `AnalyticsIngestionDrop`).
- **Grafana Managed Alerting (`monitoring/grafana/provisioning/alerting/suqafuran-alerts.yml`)**: 11 file-provisioned alert rules visible in Grafana → **Alerting → Alert rules**. Configure Email/Slack/Webhook notification contact points inside Grafana UI → **Alerting → Contact points** (keep webhook secrets out of Git).

---

## 10. Backup, Recovery & Troubleshooting

### Backup & Recovery
- **PostgreSQL Analytics Tables:** Automatically included in DigitalOcean Managed PostgreSQL daily automated backups and point-in-time recovery (PITR).
- **Grafana Configuration:** All 7 dashboards, datasources, and 11 alert rules are stored as Infrastructure-as-Code in Git under `monitoring/grafana/provisioning/`. Rebuilding Grafana from scratch restores the complete monitoring setup automatically.
- **Prometheus Metrics:** Stored in Docker volume `prometheus_data` with 30-day retention (`--storage.tsdb.retention.time=30d`).

### Common Troubleshooting
1. **No live visitors showing in Dashboard 01:**
   - Verify Redis is healthy: `docker compose exec redis redis-cli ping`
   - Check recent events in PostgreSQL: `SELECT COUNT(*), MAX(occurred_at) FROM visitor_analytics_event WHERE is_test = FALSE;`
   - Verify Celery Beat is running `refresh_live_visitor_metrics` every 60s.
2. **Safe Production Smoke Test (Zero Data Pollution):**
   Send a single event with `"is_test": true` to `POST /api/v1/analytics/events` — it verifies end-to-end validation and DB writes while being excluded from Redis live gauges and every Grafana panel (`WHERE is_test = FALSE`).
3. **High PostgreSQL Connection Count Alert (`>= 21 / 25`):**
   - Check active connections: `SELECT application_name, state, COUNT(*) FROM pg_stat_activity GROUP BY 1, 2;`
   - Confirm Grafana's PostgreSQL datasource `maxOpenConns` remains `2` and `postgres-exporter` is not running unless the DB tier has been upgraded.

---

## 11. Automated Scheduled Intelligence Reports (EAT) & Immediate Critical Alerts

### Daily Reporting Schedule (`Africa/Nairobi` / EAT)
Evaluated every 5 minutes by Celery Beat (`dispatch_scheduled_intelligence_reports`) using `ZoneInfo("Africa/Nairobi")` with strict per-day deduplication (`{report_type}:{YYYY-MM-DD_EAT}`):
- **07:00 EAT — Morning Intelligence Report:** Previous full EAT day + overnight activity, registered vs anonymous visitors, top cities, popular & zero-result searches, registrations & seller signups, OTP & password-reset health, email delivery, messaging metadata, infrastructure health & 24h alerts.
- **12:00 EAT — Midday Intelligence Report:** Explicitly marked partial-day snapshot since 07:00 EAT, currently active visitors, authorized registered visitor table, top cities, current searches, product & category engagement, OTP/email/messaging stats & live infrastructure health.
- **17:00 EAT — Evening Intelligence Report:** Full-day snapshot with previous-day comparison deltas, new vs returning, registered vs anonymous, search demand & missing inventory gaps, buyer & seller conversion, seller performance, and automated actionable recommendations.

### Delivery & Admin Management APIs (Administrator-Only)
- Delivery uses **Resend** primary with automatic **SMTP** fallback (`email_dispatcher.dispatch(..., preferred_provider="resend", cc=...)`), up to 3 automatic retries, and full history logging in `analytics_report_history`.
- `GET /api/v1/analytics/reports/schedules` — List all three EAT report schedules.
- `PUT /api/v1/analytics/reports/schedules/{morning|midday|evening}` — Enable/disable, change EAT hour/minute, update `recipients` and `cc_recipients`, or toggle `include_registered_names`.
- `GET /api/v1/analytics/reports/history` — Inspect generated/dispatched timestamps, providers, attempts, and errors.
- `GET /api/v1/analytics/reports/preview/{morning|midday|evening}` — Live HTML email preview.
- `POST /api/v1/analytics/reports/send/{morning|midday|evening}` — Immediately generate & dispatch a live report email.
- `GET /api/v1/analytics/alerts/history` & `POST /api/v1/analytics/alerts/evaluate` — Event-driven critical alerts (API downtime, 5xx spikes, registration drop-off, OTP/email failure spikes, suspicious auth activity, traffic drops, DB pool saturation, Redis outage, Celery task failures) with 30-minute cooldown deduplication.

