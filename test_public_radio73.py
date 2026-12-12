import unittest,tempfile,sqlite3
from pathlib import Path
import public_radio_lookup as r
import opencellid_pilot as o
class Lookup(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.db=Path(self.tmp.name)/'ocid.db'
        self.bakom=Path(self.tmp.name)/'bakom.db'
        with sqlite3.connect(self.db) as db:
            db.executescript('CREATE TABLE metadata(key,value);CREATE TABLE cell(radio,mnc,area,cell_id,unit,lon,lat,estimated_range,samples,first_seen,last_seen);')
            db.executemany('INSERT INTO metadata VALUES(?,?)',[('schema','2'),('mcc','228'),('license',o.LICENSE),('imported','2026-12-12'),('sha256','a'*64)])
            db.executemany('INSERT INTO cell VALUES(?,?,?,?,?,?,?,?,?,?,?)',[(radio,1,804,cid,None,8,47,2000,5,1790000000,1791000000) for radio,cid in [('GSM',1),('UMTS',1),('LTE',1),('NR',2**35)]])
        e,n=r.lv95(8,47)
        with sqlite3.connect(self.bakom) as db:
            db.executescript('CREATE TABLE metadata(key,value);CREATE TABLE station(id INTEGER PRIMARY KEY,name,operator,east,north,technology,site_type);')
            db.executemany('INSERT INTO metadata VALUES(?,?)',[('crs','EPSG:2056'),('published','2026-12-11')])
            db.executemany('INSERT INTO station(name,operator,east,north,technology,site_type) VALUES(?,?,?,?,?,?)',[('QA station','Swisscom',e+100,n,'4G','Outdoor'),('QA wrong technology','Swisscom',e,n,'3G','Outdoor'),('QA wrong operator','Salt',e,n,'4G','Outdoor'),('QA far','Swisscom',e+4000,n,'4G','Outdoor')])
    def test_complete_tuple_and_nr_width(self):
        for radio,cid in [('GSM','1'),('UMTS','1'),('LTE','1'),('NR',str(2**35))]:
            x=r.lookup(dict(radio=radio,mnc='1',area='804',cell=cid),self.db)
            self.assertEqual(x['status'],'exact_record')
        self.assertEqual(r.lookup(dict(radio='LTE',mnc='1',area='805',cell='1'),self.db)['status'],'not_found')
        with self.assertRaises(ValueError):r.lookup(dict(radio='LTE',mnc='1',area='804',cell=str(2**35)),self.db)
    def test_candidate_filter(self):
        x=r.lookup(dict(radio='LTE',mnc='1',area='804',cell='1'),self.db)
        y=r.nearby(x,self.bakom)
        self.assertEqual(y['status'],'candidate_review')
        self.assertEqual([(a['name'],a['distance_m']) for a in y['items']],[('QA station',100)])
        self.assertEqual(r.nearby(dict(x,status='not_found'),self.bakom)['items'],[])
