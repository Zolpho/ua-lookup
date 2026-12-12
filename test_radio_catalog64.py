import unittest,sqlite3,tempfile
from pathlib import Path
from datetime import datetime,timezone
import radio_catalog as r
class Catalog(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.db=Path(self.tmp.name)/'fixture.db'
        with sqlite3.connect(self.db) as db:
            db.executescript('CREATE TABLE metadata(key,value);CREATE TABLE station(id INTEGER PRIMARY KEY,name,operator,east,north,technology,site_type,power,site_sheet,adaptive);')
            db.executemany('INSERT INTO metadata VALUES(?,?)',[('features','4'),('published','2026-12-11'),('imported','2026-12-12')])
            for name,op in [('Salt QA_1','Salt'),('Salt QA_1','Salt'),('Salt QA2','Salt'),('Swisscom QA','Swisscom')]:
                db.execute('INSERT INTO station(name,operator,east,north,technology,site_type,power,site_sheet,adaptive) VALUES(?,?,?,?,?,?,?,?,?)',(name,op,2600000,1200000,'4G','Outdoor','','',''))
    def test_public_matches_not_mappings(self):
        for name,op,match,n in [('Salt QA_1','Salt','ambiguous_exact',2),('Swisscom QA','','unique_exact',1),('Salt QA','','prefix_only',3),('Salt%','','not_found',0),('Salt QA','Swisscom','not_found',0)]:
            x=r.catalog(name,op,self.db);self.assertEqual((x['match'],len(x['rows'])),(match,n))
        self.assertEqual(r.overview(self.db)['features'],4)
    def test_invalid_input_and_metadata(self):
        for name,op in [('Sa',''),('Salt','Invalid'),('Salt\n','')]:
            with self.assertRaises(ValueError):r.catalog(name,op,self.db)
        with sqlite3.connect(self.db) as db:db.execute("UPDATE metadata SET value='5' WHERE key='features'")
        with self.assertRaises(ValueError):r.catalog('Salt','',self.db)
    def test_freshness(self):
        now=datetime(2026,12,12,tzinfo=timezone.utc)
        self.assertEqual(r.freshness('2026-12-11',now),'recent')
        self.assertEqual(r.freshness('2026-11-01',now),'older_than_7_days')
        self.assertEqual(r.freshness('2026-12-13',now),'future_date')
