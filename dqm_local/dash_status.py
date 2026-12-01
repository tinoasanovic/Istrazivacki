from logdb import *

from dash import Dash, html, dcc, Input, Output, Patch, callback, clientside_callback
import dash_ag_grid as dag
import datetime
import json
import status                      # KORAK 2: nasa logika statusa (status.py)

import os
import pathlib
import argparse
import getpass

import sqlalchemy
from sqlalchemy import create_engine

parser = argparse.ArgumentParser('Dash Display Test for Rundbv2')
parser.add_argument('-f', '--db', default='junk.db', type=str, help='SQLite Database file')
parser.add_argument('-o', '--oracle', action='store_true', help='Connect to Oracle Database')
parser.add_argument('-p', '--port', default=8050, type=int, help='Port to serve the dashboard on')
args = parser.parse_args()


# ---------------------------------------------------------------- database

try:
    if args.oracle:
        import oracledb
        oracledb.init_oracle_client()

        connectS = ("(DESCRIPTION = (ADDRESS=(PROTOCOL = TCP)(HOST = int2r-s.cern.ch)(PORT = 10121))"
                    "(CONNECT_DATA= (SERVICE_NAME = int2r_lb.cern.ch)(SERVER = DEDICATED)))")
        print(f'Trying to connect to oracle using {connectS}')
        dbEngine = create_engine("oracle+oracledb://", connect_args={
            "user": "ecal_p2ug_conf_dev",
            # password from ECAL_DB_PASSWORD if set, otherwise prompt
            "password": os.environ.get('ECAL_DB_PASSWORD') or getpass.getpass(),
            "dsn": connectS})
        session = Session(dbEngine)
        sourceLabel = 'Oracle · int2r_lb.cern.ch'
    else:
        path = pathlib.Path(args.db)
        if not path.exists():
            print(f'Error database {path} does not exist!')
            exit()
        print(f'Opening {path.absolute()}')
        dbEngine = create_engine(f'sqlite:///{path.absolute()}', connect_args={'autocommit': True})
        session = Session(dbEngine)
        session.execute(sqlalchemy.text("PRAGMA foreign_keys=ON"))
        sourceLabel = f'SQLite · {path.name}'
except Exception as e:
    print(f'Error opening dB {e}')
    exit()


def fmt_time(t):
    """Datetime or unix timestamp -> readable string."""
    if isinstance(t, (int, float)):
        t = datetime.datetime.fromtimestamp(t)
    return t.strftime('%Y-%m-%d %H:%M:%S') if isinstance(t, datetime.datetime) else str(t or '')


def fmt_duration(start, end):
    """Trajanje runa kao 1h 05m; prazno ako nema oba vremena."""
    if not isinstance(start, datetime.datetime) or not isinstance(end, datetime.datetime):
        return ''
    m = int((end - start).total_seconds() // 60)
    return f'{m // 60}h {m % 60:02d}m'


def load_data():
    """Read runs and entries from the database. 'id' is the (unique, string) grid row id."""
    session.expire_all()
    runs = [{'id': str(r.run_number), 'run_number': r.run_number, 'supermodule': r.sm,
             'starttime': fmt_time(r.starttime), 'endtime': fmt_time(r.endtime),
             'entries': len(r.entries)}
            for r in session.execute(select(RunInfo)).scalars()]
    entries = [{'id': f'{e.run_number}-{e.entry_id}', 'run_number': e.run_number,
                'entry_id': e.entry_id, 'test_name': e.test.name, 'func_name': e.func_name,
                'results': e.result, 'timestamp': fmt_time(e.test_timestamp)}
               for e in session.execute(select(Entry)).scalars()]
    nTests = len(session.execute(select(Test)).scalars().all())
    return runs, entries, nTests


# ---- KORAK 2: matrica run x test ----
LABEL = {status.GOOD: 'OK', status.BAD: 'BAD', status.MISSING: 'NOT RUN'}


def load_matrix():
    """Redovi za matricu: jedan redak po runu, jedan stupac po testu iz kataloga."""
    session.expire_all()
    test_names = [t.name for t in session.execute(select(Test).order_by(Test.id)).scalars()]
    run_infos = {r.run_number: r for r in session.execute(select(RunInfo)).scalars()}
    run_numbers = sorted(run_infos)
    entries = [{'run_number': e.run_number, 'test_name': e.test.name, 'results': e.result}
               for e in session.execute(select(Entry)).scalars()]
    matrix = status.build_matrix(entries, test_names, run_numbers)
    rows = [{'id': str(run), 'run_number': run, 'run_status': status.run_status(matrix[run]),
             'supermodule': run_infos[run].sm, 'starttime': fmt_time(run_infos[run].starttime),
             'duration': fmt_duration(run_infos[run].starttime, run_infos[run].endtime),
             **{t: LABEL[matrix[run][t]] for t in test_names}}
            for run in reversed(run_numbers)]                    # najnoviji run prvi
    counts = {s: sum(1 for r in matrix.values() for v in r.values() if v == s)
              for s in (status.GOOD, status.BAD, status.MISSING)}
    return rows, counts


TEST_NAMES = [t.name for t in session.execute(select(Test).order_by(Test.id)).scalars()]

matrixColumns = [
    {'headerName': 'Run #', 'field': 'run_number', 'maxWidth': 100, 'pinned': 'left'},
    {'headerName': 'Run status', 'field': 'run_status', 'maxWidth': 140, 'pinned': 'left',
     'cellClassRules': {'st-good': "params.value === 'OK'",
                        'st-bad': "params.value === 'BAD'",
                        'st-warn': "params.value === 'INCOMPLETE'"}},
    # metapodaci runa (iz run_info), uski stupci lijevo od testova
    {'headerName': 'SM', 'field': 'supermodule', 'minWidth': 80, 'maxWidth': 100},
    {'headerName': 'Start', 'field': 'starttime', 'minWidth': 160, 'maxWidth': 180},
    {'headerName': 'Duration', 'field': 'duration', 'minWidth': 90, 'maxWidth': 110},
] + [
    {'headerName': t, 'field': t, 'minWidth': 110,
     'cellClassRules': {'st-good': "params.value === 'OK'",
                        'st-bad': "params.value === 'BAD'",
                        'st-missing': "params.value === 'NOT RUN'"}}
    for t in TEST_NAMES]


# ------------------------------------------------------------------ layout

def grid(grid_id, columnDefs, **options):
    return dag.AgGrid(
        id=grid_id, rowData=[], columnDefs=columnDefs, getRowId='params.data.id',
        defaultColDef={'sortable': True, 'filter': True, 'resizable': True, 'flex': 1, 'minWidth': 100},
        dashGridOptions={'pagination': True, 'paginationPageSize': 20, 'animateRows': True, **options},
        className='ag-theme-alpine', style={'height': '520px', 'width': '100%'})


def kpi(label, value_id):
    return html.Div(className='kpi', children=[
        html.Div(label, className='kpi-label'),
        html.Div('–', id=value_id, className='kpi-value')])


def card(head, body):
    return html.Div(className='card', children=[html.Div(head, className='card-head'), body])


CSS = '''
:root { --bg:#f4f6f9; --panel:#fff; --border:#e2e6ec; --text:#1b2430; --muted:#6b7686;
        --accent:#2563eb; --ok:#15803d; --bad:#b91c1c; }
:root[data-theme="dark"] { --bg:#0f141b; --panel:#171e27; --border:#263040; --text:#e6eaf0;
        --muted:#8b97a8; --accent:#60a5fa; --ok:#4ade80; --bad:#f87171; }
* { box-sizing:border-box; }
body { margin:0; background:var(--bg); color:var(--text); font-size:14px;
       font-family:-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif; }
.topbar { display:flex; align-items:center; gap:12px; flex-wrap:wrap; padding:14px 24px;
          background:var(--panel); border-bottom:1px solid var(--border); }
.topbar h1 { font-size:18px; font-weight:600; margin:0; }
.badge { font-size:12px; color:var(--muted); border:1px solid var(--border);
         border-radius:999px; padding:3px 10px; }
.spacer { flex:1; }
.updated, .hint { font-size:12px; color:var(--muted); }
.btn { font:inherit; color:var(--text); background:var(--panel); border:1px solid var(--border);
       border-radius:8px; padding:7px 14px; cursor:pointer; }
.btn:hover { border-color:var(--accent); }
.btn.primary { background:var(--accent); border-color:var(--accent); color:#fff; }
.content { padding:20px 24px; max-width:1800px; margin:0 auto; }
.kpis { display:grid; grid-template-columns:repeat(auto-fit,minmax(170px,1fr)); gap:14px; margin-bottom:18px; }
.kpi, .card { background:var(--panel); border:1px solid var(--border); border-radius:12px; }
.kpi { padding:14px 18px; }
.kpi-label { font-size:12px; color:var(--muted); text-transform:uppercase; letter-spacing:.04em; }
.kpi-value { font-size:26px; font-weight:600; margin-top:4px; font-variant-numeric:tabular-nums; }
.grids { display:grid; grid-template-columns:minmax(0,2fr) minmax(0,3fr); gap:18px; }
@media (max-width:1100px) { .grids { grid-template-columns:minmax(0,1fr); } }
.card { padding:16px; }
.card-head { display:flex; align-items:center; gap:10px; margin-bottom:12px; flex-wrap:wrap; }
.card-head h2 { font-size:15px; font-weight:600; margin:0; }
.search { font:inherit; color:var(--text); background:var(--bg); border:1px solid var(--border);
          border-radius:8px; padding:7px 12px; width:220px; }
.search:focus { outline:none; border-color:var(--accent); }
.cell-ok { color:var(--ok); font-weight:600; }
.cell-bad { color:var(--bad); font-weight:600; }
.st-good { background:color-mix(in srgb, var(--ok) 22%, var(--panel)); color:var(--ok); font-weight:600; text-align:center; }
.st-bad { background:color-mix(in srgb, var(--bad) 22%, var(--panel)); color:var(--bad); font-weight:600; text-align:center; }
.st-warn { background:color-mix(in srgb, #d97706 22%, var(--panel)); color:#b45309; font-weight:600; text-align:center; }
.st-missing { background:var(--bg); color:var(--muted); text-align:center; }
.mx { margin-bottom:18px; }
.filters { display:flex; align-items:center; gap:10px; flex-wrap:wrap; }
.filters select, .filters input { font:inherit; color:var(--text); background:var(--bg); border:1px solid var(--border); border-radius:8px; padding:6px 10px; }
.num { width:80px; }
/* Dropdown (Show) follows the page theme, same look as the Last N input */
.dash-dropdown, .dash-dropdown-content, .dash-dropdown-search-container {
    background:var(--bg) !important; color:var(--text) !important; border-color:var(--border) !important; }
.dash-dropdown { border:1px solid var(--border); border-radius:8px; font:inherit; }
.dash-dropdown:hover, .dash-dropdown[aria-expanded="true"] { border-color:var(--accent); }
.dash-dropdown-content { border:1px solid var(--border); border-radius:8px; }
.dash-dropdown-search { background:var(--panel) !important; color:var(--text) !important; }
.dash-dropdown-option { color:var(--text) !important; }
.dash-dropdown-option:hover, .dash-dropdown-option.selected { background:color-mix(in srgb, var(--accent) 18%, var(--bg)) !important; }
.dash-dropdown-value, .dash-dropdown-value-item, .dash-dropdown-trigger-icon { color:var(--text) !important; }
.json { background:var(--bg); border:1px solid var(--border); border-radius:8px; padding:10px 12px; margin:6px 0 14px; overflow:auto; max-height:320px; font-size:12px; }
.ag-root-wrapper { border-radius:8px; }
.card [class*="ag-theme"], .card .ag-root-wrapper { color-scheme:light;   /* grid colours follow the page theme */
    --ag-background-color:var(--panel); --ag-header-background-color:var(--bg);
    --ag-odd-row-background-color:var(--panel); --ag-row-hover-color:var(--bg);
    --ag-foreground-color:var(--text); --ag-text-color:var(--text); --ag-data-color:var(--text);
    --ag-header-foreground-color:var(--text); --ag-header-text-color:var(--text);
    --ag-secondary-foreground-color:var(--muted); --ag-border-color:var(--border);
    --ag-row-border-color:var(--border); --ag-menu-background-color:var(--panel);
    --ag-control-panel-background-color:var(--panel); --ag-input-border-color:var(--border);
    --ag-selected-row-background-color:color-mix(in srgb, var(--accent) 18%, var(--panel)); }
:root[data-theme="dark"] .card [class*="ag-theme"], :root[data-theme="dark"] .card .ag-root-wrapper { color-scheme:dark; }
'''

dashApp = Dash(__name__, title='ECAL Run DB')
dashApp.index_string = dashApp.index_string.replace('{%css%}', '{%css%}<style>' + CSS + '</style>')

dashApp.layout = html.Div([
    dcc.Store(id='theme-store', storage_type='local', data='light'),

    html.Div(className='topbar', children=[
        html.H1('ECAL Run DB'),
        html.Span(sourceLabel, className='badge'),
        html.Div(className='spacer'),
        html.Span(id='last-updated', className='updated'),
        html.Button('Dark mode', id='theme-btn', className='btn'),
        html.Button('Refresh', id='refresh-btn', className='btn primary'),
    ]),

    html.Div(className='content', children=[
        html.Div(className='kpis', children=[
            kpi('Runs', 'kpi-runs'),
            kpi('Tests OK', 'kpi-ok'),
            kpi('Tests BAD', 'kpi-bad'),
            kpi('Tests NOT RUN', 'kpi-missing'),
            kpi('Latest run', 'kpi-latest'),
        ]),
        html.Div(className='mx', children=[
            card([html.H2('Test status per run'),
                  html.Span('OK = passed · BAD = failed · NOT RUN = no entry for this test · INCOMPLETE = no BAD, but some test not run', className='hint'),
                  html.Div(className='spacer'),
                  html.Div(className='filters', children=[
                      html.Label('Show'),
                      dcc.Dropdown(id='f-status', value='all', clearable=False, style={'width': '190px'}, options=[
                          {'label': 'All runs', 'value': 'all'},
                          {'label': 'Only BAD runs', 'value': 'BAD'},
                          {'label': 'Only INCOMPLETE runs', 'value': 'INCOMPLETE'},
                          {'label': 'Only OK runs', 'value': 'OK'},
                          {'label': 'BAD + INCOMPLETE', 'value': 'problem'}]),
                      html.Label('Last N runs'),
                      dcc.Input(id='f-last', type='number', min=1, step=1, placeholder='all', className='num', debounce=True),
                  ])],
                 grid('matrix-grid', matrixColumns))]),
        card([html.H2('Detail', id='detail-title'),
              html.Span('Click a test cell for its raw result, or the Run # for a summary of the whole run', className='hint')],
             html.Div(id='detail-body', children='–')),
    ]),
])


# --------------------------------------------------------------- callbacks

@callback(
    Output('kpi-runs', 'children'),
    Output('kpi-ok', 'children'),
    Output('kpi-bad', 'children'),
    Output('kpi-missing', 'children'),
    Output('kpi-latest', 'children'),
    Output('last-updated', 'children'),
    Output('matrix-grid', 'rowData'),
    Input('refresh-btn', 'n_clicks'),
    Input('f-status', 'value'),
    Input('f-last', 'value'),
)
def refresh(_, f_status, f_last):
    """Runs on page load and on every Refresh click."""
    runs, entries, nTests = load_data()
    matrix_rows, counts = load_matrix()                     # KPI-evi uvijek za sve runove
    if f_last:                                              # zadnjih N runova (retci su vec najnoviji prvi)
        matrix_rows = matrix_rows[:int(f_last)]
    if f_status == 'problem':
        matrix_rows = [r for r in matrix_rows if r['run_status'] != 'OK']
    elif f_status in ('BAD', 'INCOMPLETE', 'OK'):
        matrix_rows = [r for r in matrix_rows if r['run_status'] == f_status]
    latest = max((r['run_number'] for r in runs), default='–')
    stamp = datetime.datetime.now().strftime('Updated %H:%M:%S')
    return (len(runs), counts[status.GOOD], counts[status.BAD], counts[status.MISSING],
            latest, stamp, matrix_rows)


def entry_block(e, test):
    """One entry: function, time, status, reasons (if BAD) and raw JSON."""
    st, reasons = status.entry_check(test, e.result)
    st = LABEL[st]
    try:
        pretty = json.dumps(json.loads(e.result), indent=2)
    except (TypeError, ValueError):
        pretty = str(e.result)
    parts = [html.Div([html.B(f'{e.func_name}  '), html.Span(fmt_time(e.test_timestamp), className='hint'),
                       html.Span(f'  {st}', className='cell-ok' if st == 'OK' else 'cell-bad')])]
    if reasons:
        parts.append(html.Ul([html.Li(r) for r in reasons], className='cell-bad'))
    parts.append(html.Pre(pretty, className='json'))
    return html.Div(parts)


@callback(
    Output('detail-title', 'children'),
    Output('detail-body', 'children'),
    Input('matrix-grid', 'cellClicked'),
    prevent_initial_call=True,
)
def show_detail(cell):
    """Click on a matrix cell -> reasons + raw JSON; click on Run # -> summary of the run."""
    if not cell:
        return 'Detail', '–'
    run = int(cell['rowId'])
    session.expire_all()
    entries = [e for e in session.execute(select(Entry)).scalars() if e.run_number == run]

    if cell.get('colId') in ('run_number', 'run_status'):                     # sazetak cijelog runa
        row = status.build_matrix(
            [{'run_number': run, 'test_name': e.test.name, 'results': e.result} for e in entries],
            TEST_NAMES, [run])[run]
        ok, bad, missing = status.run_summary(row)
        info = session.get(RunInfo, run)
        meta = (f'SM {info.sm} · location {info.location} · {fmt_time(info.starttime)} → '
                f'{fmt_time(info.endtime)} ({fmt_duration(info.starttime, info.endtime)})') if info else ''
        body = [html.Div(meta, className='hint'),
                html.Div(f'{len(ok)} OK · {len(bad)} BAD · {len(missing)} NOT RUN', style={'fontWeight': 600})]
        for t in bad:
            why = [r for e in entries if e.test.name == t
                   for r in status.entry_check(t, e.result)[1]]
            body += [html.Div(html.B(t), className='cell-bad'), html.Ul([html.Li(r) for r in why])]
        if missing:
            body.append(html.Div('Not run: ' + ', '.join(missing), className='hint'))
        return f'Detail · Run {run}', body

    test = cell.get('colId')
    if test not in TEST_NAMES:
        return 'Detail', 'Click a test cell or the Run # column.'
    rows = sorted((e for e in entries if e.test.name == test), key=lambda e: e.test_timestamp)
    title = f'Detail · Run {run} · {test}'
    if not rows:
        return title, 'NOT RUN: no entry in the database for this test.'
    return title, [entry_block(e, test) for e in rows]


# Dark/light toggle, done in the browser and remembered there
clientside_callback(
    """
    function(n, theme) {
        const clicked = dash_clientside.callback_context.triggered.some(t => t.prop_id.startsWith('theme-btn'));
        if (clicked) theme = theme === 'dark' ? 'light' : 'dark';
        document.documentElement.setAttribute('data-theme', theme);
        return [theme, theme === 'dark' ? 'Light mode' : 'Dark mode'];
    }
    """,
    Output('theme-store', 'data'),
    Output('theme-btn', 'children'),
    Input('theme-btn', 'n_clicks'),
    Input('theme-store', 'data'),
)


if __name__ == '__main__':
    dashApp.run(debug=True, use_reloader=False, port=args.port)