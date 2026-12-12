import unittest
from flask import Flask
from unittest.mock import patch
import radio_inventory as r
class Integration(unittest.TestCase):
    def test_read_only_public_lookup(self):
        app=Flask(__name__);app.register_blueprint(r.bp)
        with app.test_client() as c,patch('opencellid_pilot.overview',return_value=dict(status='available',records=1,technologies={'LTE':1})),patch('public_radio_lookup.report',return_value=dict(status='not_found',operator='Swisscom')) as lookup:
            p=dict(radio='LTE',mnc='1',area='804',cell='1')
            self.assertEqual(c.post('/radio-inventory/cell',data=p).status_code,200)
            lookup.assert_called_once_with(p)
            self.assertEqual(c.post('/radio-inventory/cell',data=dict(p,subscriber='invalid')).status_code,400)

    def test_exact_reference_renders_candidates(self):
        app=Flask(__name__);app.register_blueprint(r.bp)
        result=dict(status='exact_record',operator='Swisscom',radio='LTE',mcc=228,mnc=1,area=804,cell=1,record=dict(samples=5,last_seen=1790000000,estimated_range=1200),nearby=dict(note='Candidate only',items=[dict(name='QA station',technology='4G',site_type='Outdoor',distance_m=100)]))
        with app.test_client() as c,patch('opencellid_pilot.overview',return_value=dict(status='available',records=1,technologies={'LTE':1})),patch('public_radio_lookup.report',return_value=result):
            x=c.post('/radio-inventory/cell',data=dict(radio='LTE',mnc='1',area='804',cell='1'))
            self.assertEqual(x.status_code,200);self.assertIn(b'QA station',x.data)
