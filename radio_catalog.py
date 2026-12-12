"""Shared read-only OFCOM public infrastructure catalog, v1.
Station labels identify public inventory references, not cell-to-site mappings.
No subscriber records, geographic inference, network access or writes.
"""
from pathlib import Path
from contextlib import closing
from datetime import datetime,timezone
import sqlite3

DB=Path('/var/lib/nvi-bakom/bakom.sqlite3')
OPERATORS=('Swisscom','Sunrise','Salt','Other')
LIMIT=50
VERSION=1

def _metadata(db):
    meta=dict(db.execute('SELECT key,value FROM metadata'))
    counts=dict(db.execute('SELECT operator,count(*) FROM station GROUP BY operator'))
    if sum(counts.values())!=int(meta['features']):
        raise ValueError('Inventory validation failed.')
    return meta,counts

def freshness(published,now=None):
    try:
        dt=datetime.fromisoformat(published.replace('Z','+00:00'))
        if dt.tzinfo is None:dt=dt.replace(tzinfo=timezone.utc)
        days=((now or datetime.now(timezone.utc))-dt).total_seconds()/86400
        if days<0:return 'future_date'
        return 'older_than_7_days' if days>7 else 'recent'
    except (AttributeError,TypeError,ValueError):return 'unknown'

def overview(path=None):
    with closing(sqlite3.connect('file:'+str(DB if path is None else path)+'?mode=ro',uri=True,timeout=3)) as db:
        meta,counts=_metadata(db)
        lte=db.execute("SELECT count(*) FROM station WHERE technology LIKE '%4G%'").fetchone()[0]
        distinct=db.execute('SELECT count(DISTINCT name) FROM station').fetchone()[0]
        return dict(status='available',catalog_version=VERSION,published=meta['published'],imported=meta['imported'],
                    freshness=freshness(meta['published']),features=sum(counts.values()),distinct_labels=distinct,
                    lte_features=lte,operators=counts,source_sha256=meta.get('sha256'),
                    note='Public OFCOM station records; not a verified ECI/PCI-to-site mapping. Feature counts are not necessarily distinct physical sites.')

def catalog(name='',operator='',path=None):
    path=DB if path is None else path
    if not isinstance(name,str) or len(name)>200 or any(ord(x)<32 for x in name):
        raise ValueError('Enter a valid public station label.')
    if operator not in ('',)+OPERATORS:
        raise ValueError('Unknown operator.')
    if name and len(name)<3:raise ValueError('Enter at least three characters of a public station label.')
    with closing(sqlite3.connect('file:'+str(path)+'?mode=ro',uri=True,timeout=3)) as db:
        db.row_factory=sqlite3.Row
        meta,counts=_metadata(db)
        rows=[];exact_count=0
        if name:
            prefix=name.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')+'%'
            args=[prefix]
            condition="name LIKE ? ESCAPE '\\'"
            exact_args=[name]
            exact_condition='name=? COLLATE NOCASE'
            if operator:
                condition+=' AND operator=?';args.append(operator)
                exact_condition+=' AND operator=?';exact_args.append(operator)
            exact_count=db.execute('SELECT count(*) FROM station WHERE '+exact_condition,exact_args).fetchone()[0]
            sql='SELECT name,operator,east,north,technology,site_type,power,site_sheet,adaptive FROM station WHERE '+condition+' ORDER BY name COLLATE NOCASE,id LIMIT ?'
            rows=[dict(r) for r in db.execute(sql,args+[LIMIT+1])]
        match='not_requested' if not name else 'ambiguous_exact' if exact_count>1 else 'unique_exact' if exact_count==1 else 'prefix_only' if rows else 'not_found'
        return dict(meta=meta,counts=counts,rows=rows[:LIMIT],limited=len(rows)>LIMIT,exact_count=exact_count,
                    match=match,catalog_version=VERSION,freshness=freshness(meta['published']))
