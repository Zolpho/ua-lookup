"""Explicit public infrastructure reference lookup; no call or subscriber data."""
from contextlib import closing
from datetime import datetime,timezone
import sqlite3,re,math
import opencellid_pilot as ocid
import radio_catalog

OPS={1:'Swisscom',2:'Sunrise',3:'Salt'}
TECH={'GSM':'2G','UMTS':'3G','LTE':'4G','NR':'5G'}

def lookup(p,path=None):
    if not isinstance(p,dict) or set(p)!={'radio','mnc','area','cell'}:raise ValueError('Complete infrastructure tuple required.')
    radio=p['radio']
    if not isinstance(radio,str) or radio not in ocid.RADIO_BOUNDS:raise ValueError('Unsupported radio.')
    amax,cmax,_=ocid.RADIO_BOUNDS[radio]
    def number(v,maxval):
        if not isinstance(v,str) or not re.fullmatch(r'[0-9]{1,12}',v):raise ValueError('Decimal identifier required.')
        return ocid.integer(v,0,maxval)
    mnc=number(p['mnc'],999);area=number(p['area'],amax);cid=number(p['cell'],cmax)
    base=dict(radio=radio,mcc=228,mnc=mnc,area=area,cell=cid,operator=OPS.get(mnc),attribution=ocid.ATTRIBUTION,
        note='Exact public dataset tuple only. Not a measured device position or confirmed antenna.')
    path=ocid.DB if path is None else path
    try:
        with closing(sqlite3.connect('file:'+str(path)+'?mode=ro',uri=True,timeout=3)) as db:
            db.row_factory=sqlite3.Row
            meta=dict(db.execute('SELECT key,value FROM metadata'))
            if meta.get('schema')!='2' or meta.get('mcc')!='228' or meta.get('license')!=ocid.LICENSE:raise ValueError('Invalid dataset schema')
            row=db.execute('SELECT unit,lon,lat,estimated_range,samples,first_seen,last_seen FROM cell WHERE radio=? AND mnc=? AND area=? AND cell_id=?',(radio,mnc,area,cid)).fetchone()
            base.update(imported=meta['imported'],source_sha256=meta['sha256'])
            if row is None:return dict(base,status='not_found')
            return dict(base,status='exact_record',record=dict(row))
    except (sqlite3.Error,OSError,KeyError,ValueError):return dict(base,status='unavailable')

def lv95(lon,lat):
    a=(lat*3600-169028.66)/10000;b=(lon*3600-26782.5)/10000
    return (2600072.37+211455.93*b-10938.51*b*a-0.36*b*a*a-44.54*b**3,
            1200147.07+308807.95*a+3745.25*b*b+76.63*a*a-194.56*b*b*a+119.79*a**3)

def nearby(result,path=None):
    """Public-source spatial comparison; never persist derived associations."""
    base=dict(status='not_applicable',items=[],note='Nearby reported infrastructure only; no physical cell-to-station identity established. Estimated range is not positional accuracy.')
    if result['status']!='exact_record' or not result.get('operator'):return base
    r=result['record'];lat,lon=r['lat'],r['lon']
    if not (45.5<=lat<=48 and 5.5<=lon<=11):return base
    east,north=lv95(lon,lat)
    radius=3000
    path=radio_catalog.DB if path is None else path
    try:
        with closing(sqlite3.connect('file:'+str(path)+'?mode=ro',uri=True,timeout=3)) as db:
            db.row_factory=sqlite3.Row
            meta=dict(db.execute('SELECT key,value FROM metadata'))
            if meta.get('crs')!='EPSG:2056':raise ValueError()
            rows=db.execute("""SELECT name,operator,east,north,technology,site_type FROM station
                WHERE operator=? AND technology LIKE ? AND east BETWEEN ? AND ? AND north BETWEEN ? AND ?
                ORDER BY name,id LIMIT 1001""",(result['operator'],'%'+TECH[result['radio']]+'%',east-radius,east+radius,north-radius,north+radius)).fetchall()
            points=[]
            for x in rows[:1000]:
                dx=x['east']-east;dy=x['north']-north;dist=math.hypot(dx,dy)
                if math.isfinite(dist) and dist<=radius:
                    points.append(dict(name=x['name'],technology=x['technology'],site_type=x['site_type'],distance_m=round(dist),east=round(x['east']),north=round(x['north']),dx=round(dx),dy=round(dy)))
            points.sort(key=lambda x:(x['distance_m'],x['name'],x['east'],x['north']))
            return dict(base,status='candidate_review',items=points[:12],limited=len(rows)>1000 or len(points)>12,radius_m=radius,
                        center=dict(east=round(east),north=round(north)),published=meta['published'])
    except (sqlite3.Error,OSError,KeyError,ValueError):return dict(base,status='unavailable')

def report(p):
    r=lookup(p)
    r['nearby']=nearby(r)
    return r
