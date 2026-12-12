"""Read-only public OFCOM station inventory, independent of subscriber lookup."""
from pathlib import Path
from contextlib import closing
import sqlite3
from flask import Blueprint, request, render_template_string

DB=Path('/var/lib/nvi-bakom/bakom.sqlite3')
OPERATORS=('Swisscom','Sunrise','Salt','Other')
LIMIT=50
bp=Blueprint('radio_inventory',__name__)

def catalog(name='',operator='',path=None):
    path=DB if path is None else path
    if not isinstance(name,str) or len(name)>200 or any(ord(x)<32 for x in name):
        raise ValueError('Enter a valid public station label.')
    if operator not in ('',)+OPERATORS:
        raise ValueError('Unknown operator.')
    with closing(sqlite3.connect('file:'+str(path)+'?mode=ro',uri=True,timeout=3)) as db:
        db.row_factory=sqlite3.Row
        meta=dict(db.execute('SELECT key,value FROM metadata'))
        counts=dict(db.execute('SELECT operator,count(*) FROM station GROUP BY operator'))
        if sum(counts.values())!=int(meta['features']):
            raise ValueError('Inventory validation failed.')
        rows=[]
        if name:
            if len(name)<3:raise ValueError('Enter at least three characters of a public station label.')
            # Treat wildcard characters literally, with a bounded prefix search.
            prefix=name.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')+'%'
            sql="SELECT name,operator,east,north,technology,site_type,power,site_sheet,adaptive FROM station WHERE name LIKE ? ESCAPE '\\'"
            args=[prefix]
            if operator:
                sql+=' AND operator=?';args.append(operator)
            sql+=' ORDER BY name COLLATE NOCASE,id LIMIT ?';args.append(LIMIT+1)
            rows=[dict(r) for r in db.execute(sql,args)]
        return dict(meta=meta,counts=counts,rows=rows[:LIMIT],limited=len(rows)>LIMIT)

HTML="""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>UA Lookup · Radio infrastructure</title>
<style>
*{box-sizing:border-box}body{background:#101722;color:#e8edf5;font:15px system-ui,sans-serif;margin:0;padding:24px}main{max-width:1200px;margin:auto}a{color:#9ac8ff}nav{display:flex;gap:12px;flex-wrap:wrap;margin:18px 0}nav a{padding:9px 14px;border:1px solid #38485c;border-radius:8px;text-decoration:none}nav .active{background:#263b50}h1{font-size:1.7rem;margin:0}h2{font-size:1.1rem}p{line-height:1.6}.muted{color:#aab9ca}.panel{background:#172332;border:1px solid #314153;border-radius:12px;padding:18px;margin:18px 0}.metrics{display:flex;flex-wrap:wrap;gap:12px 30px}.metric{min-width:110px}.metric strong{font-size:1.4rem;display:block}form{display:flex;align-items:end;flex-wrap:wrap;gap:12px}label{display:flex;flex-direction:column;gap:6px}input,select,button{font:inherit;border-radius:7px;border:1px solid #45556a;padding:10px;background:#101722;color:#e8edf5}input{width:min(370px,80vw)}button{background:#224a70;cursor:pointer}.table{overflow:auto}table{border-collapse:collapse;width:100%;font-size:.87rem}th,td{padding:10px;text-align:left;border-bottom:1px solid #334256;vertical-align:top}th{color:#bacbde}.error{color:#ffc4a8}small{font-size:.82rem}@media(max-width:600px){body{padding:12px}.panel{padding:12px}input{width:100%}}
</style></head><body><main>
<h1>Radio infrastructure</h1>
<nav aria-label="UA Lookup pages"><a href="/">Subscriber lookup</a><a href="/mmtel-monitor">Missing MMTEL (24h)</a><a class="active" href="/radio-inventory">Radio inventory</a></nav>
<p class="muted">Official OFCOM / BAKOM public station inventory. This is not a subscriber locator or a verified serving-cell mapping.</p>
{% if data %}
<section class="panel"><h2>Local inventory</h2><div class="metrics"><div class="metric"><strong>{{ data.meta.features }}</strong>Published records</div>{% for op,n in data.counts.items() %}<div class="metric"><strong>{{ n }}</strong>{{ op }}</div>{% endfor %}</div>
<p class="muted">Source published: {{ data.meta.published }} · Imported: {{ data.meta.imported }} UTC<br><a href="https://opendata.swiss/en/dataset/mobilfunkanlagen" target="_blank" rel="noopener noreferrer">Official OFCOM dataset</a> · <a href="https://carteantennesuisse.ch/" target="_blank" rel="noopener noreferrer">Carte Antenne Suisse (independent reference)</a></p></section>
{% endif %}
<section class="panel"><h2>Search public station labels</h2><form method="get" action="/radio-inventory"><label>Station name / prefix<input type="text" name="station" maxlength="200" minlength="3" placeholder="e.g. Salt BE_" value="{{ station }}" required autocomplete="off"></label><label>Operator<select name="operator"><option value="">All operators</option>{% for op in operators %}<option value="{{ op }}"{% if op==operator %} selected{% endif %}>{{ op }}</option>{% endfor %}</select></label><button type="submit">Search inventory</button></form>
<p class="muted">Enter a published infrastructure name, not a phone number, IMSI or ECI. The search does not call Google or query registration records.</p>
{% if error %}<p class="error">{{ error }}</p>{% endif %}
{% if data and station %}{% if data.rows %}
<p>{{ data.rows|length }} matching records{% if data.limited %} (limit reached; refine the station prefix){% endif %}.</p>
<div class="table"><table><thead><tr><th>Station</th><th>Operator</th><th>Technology</th><th>Site type</th><th>Power</th><th>Site sheet</th><th>LV95 (E / N)</th></tr></thead><tbody>
{% for r in data.rows %}<tr><td>{{ r.name }}</td><td>{{ r.operator }}</td><td>{{ r.technology }}</td><td>{{ r.site_type }}</td><td>{{ r.power }}</td><td>{{ r.site_sheet }}</td><td>{{ r.east|round(0)|int }} / {{ r.north|round(0)|int }}</td></tr>{% endfor %}</tbody></table></div>
{% else %}<p>No matching station labels.</p>{% endif %}{% endif %}
</section><p class="muted"><small>Public inventory features may include multiple records for the same station. No physical serving antenna is inferred. Google cell estimates remain independent.</small></p></main></body></html>"""

@bp.get('/radio-inventory')
def page():
    station=(request.args.get('station') or '').strip()
    operator=request.args.get('operator','')
    data=None;error=None;status=200
    try:
        data=catalog(station,operator)
    except ValueError:
        error='Enter a valid public station prefix of at least three characters and a supported operator.';status=400
    except (sqlite3.Error,OSError,KeyError):
        error='Local public inventory unavailable. Please retry later.';status=503
    return render_template_string(HTML,data=data,error=error,station=station[:200],operator=operator,operators=OPERATORS),status,{'Cache-Control':'no-store'}
