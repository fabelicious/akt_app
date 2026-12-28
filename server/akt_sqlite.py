#!/usr/bin/env python3
"""AKT-100 local SQLite service. Python standard library only; loopback by default."""
import argparse, json, os, sqlite3
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

BASE = Path(__file__).resolve().parent
DEFAULT_DB = BASE / "data" / "akt100.sqlite3"
SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS securities(
 ticker TEXT PRIMARY KEY COLLATE NOCASE, name TEXT NOT NULL DEFAULT '',
 wkn TEXT NOT NULL DEFAULT '', isin TEXT NOT NULL DEFAULT '',
 exchange TEXT NOT NULL DEFAULT '', currency TEXT NOT NULL DEFAULT '',
 asset_type TEXT NOT NULL DEFAULT 'stock', active INTEGER NOT NULL DEFAULT 1,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS daily_prices(
 ticker TEXT NOT NULL COLLATE NOCASE REFERENCES securities(ticker) ON DELETE CASCADE,
 trade_date TEXT NOT NULL, open REAL, high REAL, low REAL, close REAL NOT NULL,
 adjusted_close REAL, volume INTEGER, source TEXT NOT NULL DEFAULT '',
 fetched_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(ticker,trade_date));
CREATE INDEX IF NOT EXISTS idx_prices_date ON daily_prices(trade_date);
CREATE TABLE IF NOT EXISTS indicators(
 ticker TEXT NOT NULL COLLATE NOCASE REFERENCES securities(ticker) ON DELETE CASCADE,
 trade_date TEXT NOT NULL, sma20 REAL, sma50 REAL, sma200 REAL, rsi14 REAL,
 macd REAL, macd_signal REAL, macd_histogram REAL, volatility20 REAL,
 volume_ratio REAL, akt_score REAL, model_version TEXT NOT NULL DEFAULT 'akt100-v1',
 calculated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 PRIMARY KEY(ticker,trade_date,model_version));
CREATE TABLE IF NOT EXISTS signals(
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 ticker TEXT NOT NULL COLLATE NOCASE REFERENCES securities(ticker) ON DELETE CASCADE,
 signal_date TEXT NOT NULL, signal_type TEXT NOT NULL, score REAL, price REAL,
 buy_zone_low REAL, buy_zone_high REAL, stop_loss REAL, target_price REAL,
 risk_reward REAL, model_version TEXT NOT NULL DEFAULT 'akt100-v1',
 details_json TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(ticker,signal_date,signal_type,model_version));
CREATE INDEX IF NOT EXISTS idx_signals_date ON signals(signal_date);
CREATE TABLE IF NOT EXISTS watchlist_items(
 watchlist_id TEXT NOT NULL DEFAULT 'default',
 ticker TEXT NOT NULL COLLATE NOCASE REFERENCES securities(ticker) ON DELETE CASCADE,
 added_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, note TEXT NOT NULL DEFAULT '',
 PRIMARY KEY(watchlist_id,ticker));
CREATE TABLE IF NOT EXISTS app_meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
"""
def connect(db_path=DEFAULT_DB):
 p=Path(db_path).expanduser().resolve(); p.parent.mkdir(parents=True,exist_ok=True)
 c=sqlite3.connect(p,timeout=30); c.row_factory=sqlite3.Row
 c.execute("PRAGMA foreign_keys=ON"); c.execute("PRAGMA busy_timeout=30000")
 return c
def init_db(db_path=DEFAULT_DB):
 with connect(db_path) as c:
  c.execute("PRAGMA journal_mode=WAL"); c.execute("PRAGMA synchronous=NORMAL")
  c.executescript(SCHEMA)
  c.execute("INSERT INTO app_meta(key,value) VALUES('schema_version','1') ON CONFLICT(key) DO UPDATE SET value=excluded.value")
def upsert_security(c,x):
 t=str(x.get("ticker","")).strip().upper()
 if not t or len(t)>40: raise ValueError("ticker fehlt oder ungültig")
 c.execute("""INSERT INTO securities(ticker,name,wkn,isin,exchange,currency,asset_type,active,updated_at)
 VALUES(?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP) ON CONFLICT(ticker) DO UPDATE SET
 name=CASE WHEN excluded.name<>'' THEN excluded.name ELSE securities.name END,
 wkn=CASE WHEN excluded.wkn<>'' THEN excluded.wkn ELSE securities.wkn END,
 isin=CASE WHEN excluded.isin<>'' THEN excluded.isin ELSE securities.isin END,
 exchange=CASE WHEN excluded.exchange<>'' THEN excluded.exchange ELSE securities.exchange END,
 currency=CASE WHEN excluded.currency<>'' THEN excluded.currency ELSE securities.currency END,
 asset_type=excluded.asset_type,active=excluded.active,updated_at=CURRENT_TIMESTAMP""",
 (t,str(x.get("name","")),str(x.get("wkn","")),str(x.get("isin","")),str(x.get("exchange","")),str(x.get("currency","")),str(x.get("asset_type","stock")),1 if x.get("active",True) else 0))
 return t
def upsert_prices(c,ticker,bars,source=""):
 t=ticker.strip().upper()
 if not c.execute("SELECT 1 FROM securities WHERE ticker=?",(t,)).fetchone(): raise ValueError("unbekanntes Wertpapier; zuerst anlegen: "+t)
 rows=[]
 for b in bars:
  d=str(b.get("date",""))[:10]; date.fromisoformat(d); close=float(b["close"])
  if close<=0: raise ValueError("Schlusskurs muss positiv sein")
  def n(k): return None if b.get(k) in (None,"") else float(b[k])
  v=b.get("volume")
  rows.append((t,d,n("open"),n("high"),n("low"),close,n("adjusted_close"),None if v in (None,"") else int(v),source))
 c.executemany("""INSERT INTO daily_prices(ticker,trade_date,open,high,low,close,adjusted_close,volume,source)
 VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(ticker,trade_date) DO UPDATE SET
 open=excluded.open,high=excluded.high,low=excluded.low,close=excluded.close,
 adjusted_close=excluded.adjusted_close,volume=excluded.volume,source=excluded.source,
 fetched_at=CURRENT_TIMESTAMP""",rows)
 return len(rows)
class Handler(BaseHTTPRequestHandler):
 server_version="AKT100SQLite/1.0"
 def send_json(self,status,obj):
  b=json.dumps(obj,ensure_ascii=False).encode()
  self.send_response(status); self.send_header("Content-Type","application/json; charset=utf-8")
  self.send_header("Content-Length",str(len(b))); self.send_header("Cache-Control","no-store")
  self.end_headers(); self.wfile.write(b)
 def body(self):
  n=int(self.headers.get("Content-Length","0"))
  if n>2_000_000: raise ValueError("Request zu groß (max. 2 MB)")
  return json.loads(self.rfile.read(n) or b"{}")
 def do_GET(self):
  p=urlparse(self.path)
  try:
   with connect(self.server.db_path) as c:
    if p.path=="/health":
     counts={t:c.execute("SELECT COUNT(*) FROM "+t).fetchone()[0] for t in ("securities","daily_prices","indicators","signals","watchlist_items")}
     return self.send_json(200,{"ok":True,"database":Path(self.server.db_path).name,"counts":counts})
    if p.path=="/api/v1/securities":
     return self.send_json(200,{"items":[dict(x) for x in c.execute("SELECT * FROM securities WHERE active=1 ORDER BY ticker")]})
    parts=p.path.strip("/").split("/")
    if len(parts)==5 and parts[:3]==["api","v1","securities"] and parts[4]=="prices":
     t=parts[3].upper(); limit=min(5000,max(1,int(parse_qs(p.query).get("limit",["500"])[0])))
     rows=c.execute("SELECT trade_date AS date,open,high,low,close,adjusted_close,volume,source FROM daily_prices WHERE ticker=? ORDER BY trade_date DESC LIMIT ?",(t,limit)).fetchall()
     return self.send_json(200,{"ticker":t,"items":[dict(x) for x in reversed(rows)]})
    if p.path=="/api/v1/signals":
     limit=min(1000,max(1,int(parse_qs(p.query).get("limit",["100"])[0])))
     return self.send_json(200,{"items":[dict(x) for x in c.execute("SELECT * FROM signals ORDER BY signal_date DESC,id DESC LIMIT ?",(limit,))]})
    return self.send_json(404,{"error":"not found"})
  except Exception as e: return self.send_json(500,{"error":str(e)})
 def do_POST(self):
  try:
   x=self.body()
   with connect(self.server.db_path) as c:
    if self.path=="/api/v1/securities": return self.send_json(201,{"ok":True,"ticker":upsert_security(c,x)})
    if self.path=="/api/v1/prices/bulk":
     n=upsert_prices(c,str(x.get("ticker","")),x.get("bars",[]),str(x.get("source","")))
     return self.send_json(200,{"ok":True,"upserted":n})
    return self.send_json(404,{"error":"not found"})
  except (ValueError,KeyError,TypeError,json.JSONDecodeError) as e: return self.send_json(400,{"error":str(e)})
  except Exception as e: return self.send_json(500,{"error":str(e)})
 def log_message(self,fmt,*args): print("[AKT-SQLite] "+fmt%args)
def main():
 a=argparse.ArgumentParser(); a.add_argument("--db",default=os.environ.get("AKT_DB_PATH",str(DEFAULT_DB)))
 a.add_argument("--host",default=os.environ.get("AKT_HOST","127.0.0.1")); a.add_argument("--port",type=int,default=int(os.environ.get("AKT_PORT","8787")))
 a.add_argument("--init-db",action="store_true"); x=a.parse_args(); init_db(x.db)
 if x.init_db: print("SQLite initialisiert:",Path(x.db).resolve()); return
 s=ThreadingHTTPServer((x.host,x.port),Handler); s.db_path=x.db
 print("AKT SQLite API:",x.host,x.port,"DB:",Path(x.db).resolve())
 try: s.serve_forever()
 except KeyboardInterrupt: print("Beendet.")
 finally: s.server_close()
if __name__=="__main__": main()
