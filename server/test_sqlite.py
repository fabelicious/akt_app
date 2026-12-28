import tempfile, unittest
from pathlib import Path
from akt_sqlite import connect, init_db, upsert_prices, upsert_security
class SQLiteTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(); self.db=Path(self.tmp.name)/"test.sqlite3"; init_db(self.db)
 def tearDown(self): self.tmp.cleanup()
 def test_schema(self):
  with connect(self.db) as c:
   names={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
   self.assertTrue({"securities","daily_prices","indicators","signals","watchlist_items","app_meta"}.issubset(names))
 def test_upsert(self):
  with connect(self.db) as c:
   upsert_security(c,{"ticker":"NVDA","name":"NVIDIA","wkn":"918422"})
   upsert_prices(c,"NVDA",[{"date":"2026-12-24","close":184,"volume":1000},{"date":"2026-12-24","close":185,"volume":1100}],"test")
   r=c.execute("SELECT close,volume FROM daily_prices WHERE ticker='NVDA'").fetchone()
   self.assertEqual((r["close"],r["volume"]),(185,1100))
 def test_unknown_ticker(self):
  with connect(self.db) as c:
   with self.assertRaises(ValueError): upsert_prices(c,"MISSING",[{"date":"2026-12-24","close":1}])
if __name__=="__main__": unittest.main()
