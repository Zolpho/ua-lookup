"""Read-only public OFCOM station inventory, independent of subscriber lookup."""
from pathlib import Path
from contextlib import closing
import sqlite3
from flask import Blueprint, request, render_template_string

import radio_catalog
import public_radio_lookup,opencellid_pilot
DB=radio_catalog.DB
OPERATORS=radio_catalog.OPERATORS
LIMIT=radio_catalog.LIMIT
bp=Blueprint('radio_inventory',__name__)

def catalog(name='',operator='',path=None):
    return radio_catalog.catalog(name,operator,DB if path is None else path)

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
<p class="muted">Source published: {{ data.meta.published }} · Imported: {{ data.meta.imported }} UTC · Snapshot freshness: {{ data.freshness|replace('_',' ') }} · Catalog interface v{{ data.catalog_version }}<br><a href="https://opendata.swiss/en/dataset/mobilfunkanlagen" target="_blank" rel="noopener noreferrer">Official OFCOM dataset</a> · <a href="https://carteantennesuisse.ch/" target="_blank" rel="noopener noreferrer">Carte Antenne Suisse (independent reference)</a></p></section>
{% endif %}
<section class="panel"><h2>Search public station labels</h2><form method="get" action="/radio-inventory"><label>Station name / prefix<input type="text" name="station" maxlength="200" minlength="3" placeholder="e.g. Salt BE_" value="{{ station }}" required autocomplete="off"></label><label>Operator<select name="operator"><option value="">All operators</option>{% for op in operators %}<option value="{{ op }}"{% if op==operator %} selected{% endif %}>{{ op }}</option>{% endfor %}</select></label><button type="submit">Search inventory</button></form>
<p class="muted">Enter a published infrastructure name, not a phone number, IMSI or ECI. The search does not call Google or query registration records.</p>
{% if error %}<p class="error">{{ error }}</p>{% endif %}
{% if data and station %}{% if data.rows %}
<p>{% if data.match=='unique_exact' %}One exact published label. {% elif data.match=='ambiguous_exact' %}Multiple records share the exact label. {% else %}Prefix matches only. {% endif %}{{ data.rows|length }} matching records{% if data.limited %} (limit reached; refine the station prefix){% endif %}.</p>
<div class="table"><table><thead><tr><th>Station</th><th>Operator</th><th>Technology</th><th>Site type</th><th>Power</th><th>Site sheet</th><th>LV95 (E / N)</th></tr></thead><tbody>
{% for r in data.rows %}<tr><td>{{ r.name }}</td><td>{{ r.operator }}</td><td>{{ r.technology }}</td><td>{{ r.site_type }}</td><td>{{ r.power }}</td><td>{{ r.site_sheet }}</td><td>{{ r.east|round(0)|int }} / {{ r.north|round(0)|int }}</td></tr>{% endfor %}</tbody></table></div>
{% else %}<p>No matching station labels.</p>{% endif %}{% endif %}
</section>
<section class="panel"><h2>OpenCellID offline radio lookup</h2>
<p class="muted">Swiss MCC 228. Public infrastructure references only, no subscriber lookup or external request. <a href="https://opencellid.org/">OpenCellID</a> · <a href="https://creativecommons.org/licenses/by-sa/4.0/">CC BY-SA 4.0</a> (filtered and normalized).</p>
{% if ocid.status=='available' %}<p>{{ ocid.records }} radio records · {% for tech,n in ocid.technologies.items() %}{{ tech }}: {{ n }}{% if not loop.last %} · {% endif %}{% endfor %}</p>
<form method="post" action="/radio-inventory/cell">
<label>Radio<select name="radio">{% for tech in ['GSM','UMTS','LTE','NR'] %}<option{% if tech==fields.radio %} selected{% endif %}>{{ tech }}</option>{% endfor %}</select></label>
{% for name,label in [('mnc','MNC'),('area','LAC / TAC'),('cell','Cell identifier')] %}<label>{{ label }} (decimal)<input name="{{ name }}" inputmode="numeric" maxlength="12" pattern="[0-9]{1,12}" value="{{ fields[name] }}" required autocomplete="off"></label>{% endfor %}<button type="submit">Find public cell record</button></form>
{% else %}<p>OpenCellID snapshot unavailable.</p>{% endif %}
{% if cell_error %}<p class="error">{{ cell_error }}</p>{% endif %}
{% if cell_result %}<p>{{ cell_result.status|replace('_',' ') }} · {{ cell_result.operator or 'Operator not mapped' }}</p>
{% if cell_result.status=='exact_record' %}<p>{{ cell_result.radio }} · MCC {{ cell_result.mcc }} / MNC {{ cell_result.mnc }} / area {{ cell_result.area }} / cell {{ cell_result.cell }} · {{ cell_result.record.samples }} measurements · last seen {{ cell_result.last_seen_iso }} · estimated range {{ cell_result.record.estimated_range }} m (not accuracy)</p>
<h2>Nearby BAKOM infrastructure candidates</h2><p class="muted">{{ cell_result.nearby.note }}</p>
{% if cell_result.nearby['items'] %}<div class="table"><table><thead><tr><th>Station</th><th>Technology</th><th>Site type</th><th>Distance from estimate</th></tr></thead><tbody>{% for r in cell_result.nearby['items'] %}<tr><td>{{ r.name }}</td><td>{{ r.technology }}</td><td>{{ r.site_type }}</td><td>{{ r.distance_m }} m</td></tr>{% endfor %}</tbody></table></div>{% else %}<p>No matching public station candidates.</p>{% endif %}
{% endif %}{% endif %}</section><p class="muted"><small>Public inventory features may include multiple records for the same station. No physical serving antenna is inferred. Google cell estimates remain independent.</small></p></main></body></html>"""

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
    return render_template_string(HTML,data=data,error=error,station=station[:200],operator=operator,operators=OPERATORS,ocid=opencellid_pilot.overview(),fields=dict(radio='LTE',mnc='',area='',cell=''),cell_result=None,cell_error=None),status,{'Cache-Control':'no-store'}

@bp.post('/radio-inventory/cell')
def cell_page():
    from datetime import datetime,timezone
    fields={k:(request.form.get(k) or '')[:12] for k in ('radio','mnc','area','cell')}
    result=None;error=None;status=200
    try:
        if set(request.form)!=set(fields) or any(len(request.form.getlist(k))!=1 or len(request.form[k])>12 for k in fields):raise ValueError()
        result=public_radio_lookup.report(fields)
        if result['status']=='exact_record':
            result['last_seen_iso']=datetime.fromtimestamp(result['record']['last_seen'],timezone.utc).isoformat()
    except ValueError:
        error='Supply valid complete public radio identifiers.';status=400
    return render_template_string(HTML,data=None,error=None,station='',operator='',operators=OPERATORS,ocid=opencellid_pilot.overview(),fields=fields,cell_result=result,cell_error=error),status,{'Cache-Control':'no-store'}
