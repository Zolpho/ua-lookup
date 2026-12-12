import sqlite3,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from flask import Flask
import radio_inventory as r
class Inventory(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.db=Path(self.tmp.name)/'fixture.db'
        with sqlite3.connect(self.db) as db:
            db.executescript('CREATE TABLE metadata(key,value); CREATE TABLE station(id INTEGER PRIMARY KEY,name,operator,east,north,technology,site_type,power,site_sheet,adaptive);')
            db.executemany('INSERT INTO metadata VALUES(?,?)',[('features','3'),('published','2026-12-11'),('imported','2026-12-12')])
            for n,op in [('Salt QA_1','Salt'),('Salt QA2','Salt'),('Swisscom QA','Swisscom')]:
                db.execute('INSERT INTO station(name,operator,east,north,technology,site_type,power,site_sheet,adaptive) VALUES(?,?,?,?,?,?,?,?,?)',(n,op,2600000,1200000,'4G','Outdoor','','',''))
        p=patch.object(r,'DB',self.db);p.start();self.addCleanup(p.stop)
        app=Flask(__name__);app.register_blueprint(r.bp);self.client=app.test_client()
    def test_inventory(self):
        x=self.client.get('/radio-inventory');self.assertEqual(x.status_code,200);self.assertIn(b'Local inventory',x.data)
    def test_literal_prefix_and_operator(self):
        self.assertEqual(len(r.catalog('Salt QA_','Salt')['rows']),1)
        self.assertEqual(len(r.catalog('Salt','Swisscom')['rows']),0)
        self.assertEqual(len(r.catalog('Salt%')['rows']),0)
        self.assertEqual(self.client.get('/radio-inventory?station=Sa').status_code,400)
    def test_route_search_and_unavailable(self):
        x=self.client.get('/radio-inventory?station=Swisscom')
        self.assertEqual(x.status_code,200);self.assertIn(b'Swisscom QA',x.data)
        self.db.unlink()
        self.assertEqual(self.client.get('/radio-inventory').status_code,503)
