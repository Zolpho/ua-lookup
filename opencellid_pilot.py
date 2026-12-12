"""Offline public Swiss multi-radio infrastructure dataset pilot.

No API credentials, outbound requests, subscriber data or location inference.
Coordinates and individual cell records remain in a separate licensed database;
the NVI dashboard reads only aggregate coverage. No automatic station mapping.
"""
import csv,gzip,hashlib,math,os,re,sqlite3,stat,tempfile
from pathlib import Path
from datetime import datetime,timezone
from contextlib import closing

DB=Path('/var/lib/nvi-opencellid/swiss-radio.sqlite3')
HEADER='radio,mcc,net,area,cell,unit,lon,lat,range,samples,changeable,created,updated,averageSignal'.split(',')
SOURCE='https://opencellid.org'
LICENSE='https://creativecommons.org/licenses/by-sa/4.0/'
ATTRIBUTION=dict(text='Cell tower data from OpenCellID, licensed under CC BY-SA 4.0.',source=SOURCE,license=LICENSE,
    changes='Filtered to Swiss MCC 228 and GSM, UMTS, LTE, NR; normalized into SQLite. Dashboard displays aggregate coverage only.')
MAX_COMPRESSED=256*1024*1024
MAX_EXPANDED=1024*1024*1024
MAX_ROWS=2000000
MAX_LINE=4096
RADIO_BOUNDS={'GSM':(65535,65535,None),'UMTS':(65535,0xfffffff,511),'LTE':(0xffffff,0xfffffff,503),'NR':(0xffffff,0xfffffffff,1007)}

def integer(v,lo,hi):
    if not re.fullmatch(r'[0-9]{1,12}',v):raise ValueError('Invalid numeric field')
    n=int(v)
    if not lo<=n<=hi:raise ValueError('Numeric field outside bounds')
    return n

def normal(row,now):
    if len(row)!=14:raise ValueError('Unexpected CSV column count')
    radio,mcc,mnc,area,cell,unit,lon,lat,radius,samples,changeable,created,updated,signal=row
    if mcc!='228':raise ValueError('Input must contain only MCC 228')
    if radio not in RADIO_BOUNDS:raise ValueError('Unsupported radio technology')
    area_max,cell_max,unit_max=RADIO_BOUNDS[radio]
    mnc=integer(mnc,0,999);area=integer(area,0,area_max);cell=integer(cell,0,cell_max)
    if unit in ('','-1'):unit=None
    elif unit_max is None:raise ValueError('Unexpected GSM radio unit')
    else:unit=integer(unit,0,unit_max)
    lon=float(lon);lat=float(lat)
    if not math.isfinite(lon) or not math.isfinite(lat) or not -180<=lon<=180 or not -90<=lat<=90:
        raise ValueError('Invalid estimated coordinates')
    radius=integer(radius,0,20000000);samples=integer(samples,0,1000000000)
    created=integer(created,1,now+86400);updated=integer(updated,created,now+86400)
    return (radio,mnc,area,cell,unit,lon,lat,radius,samples,created,updated)

def build(source,destination=DB,now=None,min_rows=100):
    now=int(datetime.now(timezone.utc).timestamp()) if now is None else now
    source=Path(source);destination=Path(destination)
    info=source.stat()
    if not stat.S_ISREG(info.st_mode) or not 0<info.st_size<=MAX_COMPRESSED:
        raise ValueError('Invalid compressed input size')
    if source.resolve()==destination.resolve():raise ValueError('Input and output must differ')
    fd,tmp=tempfile.mkstemp(prefix='.swiss-radio-',dir=destination.parent);os.close(fd)
    try:
        with closing(sqlite3.connect(tmp)) as db, source.open('rb') as raw:
            sha=hashlib.sha256()
            for block in iter(lambda:raw.read(1024*1024),b''):sha.update(block)
            raw.seek(0)
            db.executescript("""CREATE TABLE cell(radio TEXT NOT NULL,mnc INTEGER NOT NULL,area INTEGER NOT NULL,cell_id INTEGER NOT NULL,unit INTEGER,
                lon REAL NOT NULL,lat REAL NOT NULL,estimated_range INTEGER NOT NULL,samples INTEGER NOT NULL,
                first_seen INTEGER NOT NULL,last_seen INTEGER NOT NULL,PRIMARY KEY(radio,mnc,area,cell_id)) WITHOUT ROWID;
                CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL);""")
            total=expanded=kept=0;batch=[]
            with gzip.GzipFile(fileobj=raw,mode='rb') as gz:
                while True:
                    line=gz.readline(MAX_LINE+1)
                    if not line:break
                    expanded+=len(line)
                    if len(line)>MAX_LINE or expanded>MAX_EXPANDED:raise ValueError('Expanded input exceeds bounds')
                    row=next(csv.reader([line.decode('utf-8-sig')],strict=True))
                    if total==0 and row==HEADER:
                        total+=1;continue
                    total+=1
                    if total>MAX_ROWS+1:raise ValueError('Row limit exceeded')
                    cell=normal(row,now)
                    batch.append(cell);kept+=1
                    if len(batch)>=2000:
                        db.executemany('INSERT INTO cell VALUES(?,?,?,?,?,?,?,?,?,?,?)',batch);batch=[]
            if batch:db.executemany('INSERT INTO cell VALUES(?,?,?,?,?,?,?,?,?,?,?)',batch)
            if kept<min_rows:raise ValueError('Insufficient radio records for a country snapshot')
            # Refuse materially incomplete replacements or regressing newest observations.
            latest=db.execute('SELECT max(last_seen) FROM cell').fetchone()[0]
            if destination.exists():
                previous=overview(destination)
                if previous['status']!='available':raise ValueError('Existing snapshot invalid; review required')
                if kept<previous['records']*.7 or latest<previous['latest_seen']:
                    raise ValueError('Snapshot regressed; review required')
                current=dict(db.execute('SELECT radio,count(*) FROM cell GROUP BY radio'))
                for radio,count in previous['technologies'].items():
                    if count>=100 and current.get(radio,0)<count*.7:
                        raise ValueError('Technology coverage regressed; review required')
            meta=dict(schema='2',source=SOURCE,license=LICENSE,mcc='228',radio='multi',
                      imported=datetime.fromtimestamp(now,timezone.utc).isoformat(),
                      sha256=sha.hexdigest(),records=str(kept),input_lines=str(total))
            db.executemany('INSERT INTO metadata VALUES(?,?)',meta.items())
            db.commit()
            if db.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise ValueError('Database integrity failure')
        os.chmod(tmp,0o640)
        # Keep group-readable on the dedicated state directory; no app write access.
        os.chown(tmp,-1,destination.parent.stat().st_gid)
        os.replace(tmp,destination)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
    return overview(destination,now)

def overview(path=None,now=None):
    path=DB if path is None else Path(path)
    base=dict(attribution=ATTRIBUTION,note='Crowdsourced observations, not complete operator coverage, surveyed antenna positions or active traffic.')
    try:
        if not path.exists():return dict(base,status='awaiting_dataset')
        now=int(datetime.now(timezone.utc).timestamp()) if now is None else now
        with closing(sqlite3.connect('file:'+str(path)+'?mode=ro',uri=True,timeout=3)) as db:
            meta=dict(db.execute('SELECT key,value FROM metadata'))
            if meta['schema']!='2' or meta['mcc']!='228' or meta['radio']!='multi' or meta['license']!=LICENSE:raise ValueError()
            rows=db.execute("""SELECT radio,mnc,count(*),sum(samples),min(first_seen),max(last_seen),
                sum(CASE WHEN last_seen>=? THEN 1 ELSE 0 END),sum(CASE WHEN unit IS NOT NULL THEN 1 ELSE 0 END),
                sum(CASE WHEN unit>0 THEN 1 ELSE 0 END)
                FROM cell GROUP BY radio,mnc ORDER BY radio,mnc""",(now-90*86400,)).fetchall()
            total=sum(x[2] for x in rows)
            if total!=int(meta['records']) or not total:raise ValueError()
            return dict(base,status='available',records=total,imported=meta['imported'],source_sha256=meta['sha256'],
                        latest_seen=max(x[5] for x in rows),
                        technologies={radio:sum(x[2] for x in rows if x[0]==radio) for radio in RADIO_BOUNDS},
                        networks=[dict(radio=x[0],mnc=x[1],records=x[2],samples=x[3],first_seen=x[4],last_seen=x[5],
                                       recent_90d=x[6],unit_present=x[7],unit_nonzero=x[8]) for x in rows])
    except (sqlite3.Error,ValueError,KeyError,TypeError,OSError):return dict(base,status='unavailable')

if __name__=='__main__':
    import argparse,json
    p=argparse.ArgumentParser(description='Import an authorized OpenCellID Swiss country export, offline only.')
    p.add_argument('source',type=Path);args=p.parse_args()
    try:print(json.dumps(build(args.source),sort_keys=True))
    except (OSError,ValueError,sqlite3.Error,UnicodeError,csv.Error,EOFError) as exc:
        # Never include source row contents or secret-bearing URLs in output.
        raise SystemExit('Import rejected; previous snapshot retained. '+type(exc).__name__) from None
