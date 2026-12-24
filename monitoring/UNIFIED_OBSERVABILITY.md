# Suqafuran Unified Monitoring & Analytics Platform

## 1. Architecture Overview
- **Metrics**: Prometheus (`prometheus:9090`) scraping:
  - FastAPI `/metrics` (`backend:8000`) — `prometheus_fastapi_instrumentator` + custom business, 6-class traffic classification, HTTP status breakdown, security, mobile telemetry, Celery queue depth, and optional Cloudflare/GA4 gauges
  - Node Exporter (`node-exporter:9100`) — host CPU, RAM, disk, network
  - Redis Exporter (`redis-exporter:9121`) — Redis memory, connections, commands
  - PostgreSQL Exporter (`postgres-exporter:9187`) — PostgreSQL connections, transactions, DB health
  - cAdvisor (`cadvisor:8080`) — Docker container CPU, RAM, network, restarts
- **Logs**: Grafana Alloy (`alloy:12345`) collecting Docker container logs via `/var/run/docker.sock` and pushing to Grafana Loki (`loki:3100`).
- **Traces**: OpenTelemetry -> Jaeger (`jaeger:16686`) / Tempo (`tempo:3200`).
- **Dashboards & Alerts**: Grafana (`grafana:3000`) provisioned with Prometheus, PostgreSQL, Loki, and Jaeger datasources, `Suqafuran Unified Observability` folder (10 dashboards), and Prometheus/Grafana alert rules.

## 2. Human vs Bot Classification & Limitations
`classify_traffic_source` in `backend/app/modules/analytics/geoip.py` classifies every API request into 6 mutually exclusive classes:
1. `human` — valid browser UA with `Accept-Language`, or native Suqafuran Android/iOS app.
2. `search_crawler` — Googlebot, Bingbot, DuckDuckBot, Baiduspider, YandexBot, Slurp, Applebot.
3. `social_crawler` — Facebook, Twitter/X, LinkedIn, WhatsApp, Telegram, Discord, Slack link previews.
4. `verified_monitor` — UptimeRobot, Pingdom, Datadog, Prometheus, Grafana, Cloudflare Healthchecks.
5. `suspicious_bot` — headless browsers (`headlesschrome`, `playwright`, `puppeteer`, `selenium`), HTTP libraries (`python-requests`, `go-http-client`, `curl/`, `wget/`, `aiohttp`), scanners (`sipscan`, `zgrab`, `nuclei`, `sqlmap`), AI/SEO scrapers, empty UAs, or Cloudflare `cf-bot-score <= 10`.
6. `unknown` — non-browser/non-native requests without known bot signatures.

**Limitations**:
- Sophisticated bots spoofing full residential Chrome headers + `Accept-Language` will appear as `human` unless flagged by Cloudflare Bot Management (`cf-bot-score`) or Turnstile on auth.
- `cf-bot-score` requires Cloudflare Bot Management / Super Bot Fight Mode headers forwarded to origin.
- Native mobile traffic is separated from website traffic using `x-client-platform` / Capacitor headers and User-Agent.

## 3. External Credentials Required (Optional)
Add to root `.env` (see `.env.monitoring.example`):
- **Cloudflare**: `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ZONE_ID`
- **Google Analytics 4**: `GA4_PROPERTY_ID`, `GOOGLE_APPLICATION_CREDENTIALS`
- **Firebase Crashlytics (Android/iOS)**: Configured natively via `google-services.json` (Android) and `GoogleService-Info.plist` (iOS). In-app startup/crash/network/auth events are also reported to `POST /api/v1/monitoring/mobile-telemetry` without collecting device IDs or PII.
- **Grafana Email Alerts**: `GF_SMTP_*` variables.

## 4. Deployment & Rollback
### Deploy Core + Extended Monitoring
```bash
git pull
docker compose -f docker-compose.yml -f docker-compose.monitoring.yml up -d --build backend prometheus grafana loki alloy postgres-exporter cadvisor
```
Verify Prometheus targets at `http://localhost:9090/targets` (internal/VPN/SSH tunnel only — never expose `:9090`, `:3100`, `:9187`, `:9121`, `:8080` publicly).

### Security
- Grafana must remain behind Nginx HTTPS + admin authentication (`GF_SECURITY_ADMIN_PASSWORD`).
- `/metrics` is restricted in `nginx/suqafuran-backend.conf` (`allow 127.0.0.1; deny all;`).

### Backup & Recovery
- Back up persistent volumes (`prometheus_data`, `grafana_data`, `loki_data`) via `docker run --rm -v <vol>:/data -v $(pwd)/backups:/backup alpine tar czf /backup/<vol>.tgz /data`.

### Rollback
```bash
docker compose -f docker-compose.yml -f docker-compose.monitoring.yml stop loki alloy postgres-exporter cadvisor
docker compose up -d
```
