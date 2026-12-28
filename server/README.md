# AKT-100 SQLite – isolierter Serverbaustein

Additive Entwicklung neben der bestehenden statischen AKT-Web-App. Bestehende Oberfläche, Watchlist, Telegram-Worker und Pages-Deployments bleiben unverändert.

## Eigenschaften
- Python-Standardbibliothek only: keine pip-Abhängigkeiten.
- SQLite mit WAL, Foreign Keys, Indizes und Upsert für tägliche Kurse.
- Tabellen: securities, daily_prices, indicators, signals, watchlist_items und app_meta.
- HTTP-API für Healthcheck, Wertpapierstamm, Kurshistorie und Bulk-Import.
- Standardmäßig nur 127.0.0.1, nicht öffentlich erreichbar.

## Ubuntu-Test
```bash
cd /opt/akt-app/server
python3 akt_sqlite.py --init-db
python3 -m unittest -v
python3 akt_sqlite.py
```
Healthcheck: `curl -s http://127.0.0.1:8787/health`

Wertpapier anlegen:
```bash
curl -s -X POST http://127.0.0.1:8787/api/v1/securities -H 'Content-Type: application/json' -d '{"ticker":"NVDA","name":"NVIDIA Corporation","wkn":"918422"}'
```
Kurse importieren:
```bash
curl -s -X POST http://127.0.0.1:8787/api/v1/prices/bulk -H 'Content-Type: application/json' -d '{"ticker":"NVDA","source":"manual-test","bars":[{"date":"2026-12-24","close":184.5,"volume":1000000}]}'
```

## Sicherheit
Nicht öffentlich freigeben, nicht per Router-Portfreigabe oder Cloudflare exponieren. Für Remote-Zugriff zuerst Authentifizierung, TLS und Zugriffskontrolle ergänzen. Datenbankpfad: `server/data/akt100.sqlite3`; dieser Ordner wird nicht versioniert. Bei laufendem WAL-Modus SQLite-Backup verwenden, nicht nur die DB-Datei kopieren.

## Noch nicht enthalten
Noch kein automatischer Kursanbieter, kein automatischer Universe-Sync und keine Umstellung der Browser-Oberfläche. Diese Integrationen kommen nach Server-Test und Abgleich mit den tatsächlich laufenden Worker-Konfigurationen. Bestehende AKT-Score-Regeln bleiben vorerst unverändert.
