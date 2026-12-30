"""Clearly labeled authorized local synthetic fixtures for cross-engine verification.

Never present fixture execution as live IRCTC Air, Flipkart, or Amazon India testing.
Serves:
  /irctc/    - Local Synthetic Flight Search (one-way, round-trip, relative dates, filters, sort, login popup)
  /flipkart/ - Local Synthetic E-Commerce Store A (popup dismiss, suggestions, filters, sort, new-tab details)
  /amazon/   - Local Synthetic E-Commerce Store B (search, suggestions, material filter, price sort, availability)
  /login/    - Authorized Local Synthetic Login App (HttpOnly session cookie for Credential Vault tests)
"""
from datetime import date, timedelta
import secrets
from flask import Flask, jsonify, make_response, redirect, request

fixture_app = Flask(__name__)
_SESSIONS = set()
_SYNTH_USER = "qa_synthetic_operator"
_SYNTH_PASS = "SynthVaultPass2026"


def _future_iso(days):
    return (date.today() + timedelta(days=days)).isoformat()


@fixture_app.get("/irctc/")
def irctc_home():
    d1, d2 = _future_iso(7), _future_iso(10)
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Local Synthetic Flight Fixture</title>
<style>body{{font-family:system-ui;margin:20px;}} .banner{{background:#fff3cd;padding:8px 12px;border:1px solid #d97706;margin-bottom:12px;}}
.card{{border:1px solid #ccc;padding:10px;margin:8px 0;border-radius:6px;}} .hidden{{display:none;}}</style></head>
<body>
<div class="banner" id="fixture-banner">LOCAL SYNTHETIC FIXTURE — NOT LIVE IRCTC AIR</div>
<h1 id="page-heading">Synthetic Flight Search</h1>
<div>
  <label><input type="radio" name="trip" id="mode-oneway" value="oneway" checked> One Way</label>
  <label><input type="radio" name="trip" id="mode-roundtrip" value="roundtrip"> Round Trip</label>
</div>
<div>
  <input id="origin" aria-label="From Airport" placeholder="From (DEL)" list="airports" value="DEL">
  <input id="destination" aria-label="To Airport" placeholder="To (BOM)" list="airports" value="BOM">
  <datalist id="airports"><option value="DEL"><option value="BOM"><option value="BLR"><option value="HYD"></datalist>
  <input id="depart-date" type="date" aria-label="Departure Date" value="{d1}">
  <input id="return-date" type="date" aria-label="Return Date" value="{d2}" disabled>
  <select id="passengers" aria-label="Passengers"><option value="1">1 Adult</option><option value="2">2 Adults</option></select>
  <select id="cabin" aria-label="Travel Class"><option value="Economy">Economy</option><option value="Business">Business</option></select>
  <button id="search-flights" type="button">Search Flights</button>
</div>
<div id="controls" class="hidden">
  <label>Max Price <input id="max-price" type="number" value="9000"></label>
  <button id="apply-price-filter" type="button">Filter Price</button>
  <button id="sort-price-asc" type="button">Sort Low to High</button>
  <button id="sort-price-desc" type="button">Sort High to Low</button>
</div>
<output id="search-status">Ready</output>
<div id="flight-results"></div>
<dialog id="login-modal"><p id="login-modal-text">Sign in required before booking. Stop here for read-only verification.</p><button id="close-login-modal" type="button">Close</button></dialog>
<script>
const FLIGHTS = [
  {{id:'AI-101', airline:'Air Synth', dep:'06:15', arr:'08:30', dur:'2h 15m', price:5400, fare:'Flex'}},
  {{id:'6E-204', airline:'IndiSynth', dep:'09:45', arr:'12:00', dur:'2h 15m', price:4200, fare:'Saver'}},
  {{id:'UK-309', airline:'VistaSynth', dep:'14:10', arr:'16:25', dur:'2h 15m', price:7800, fare:'Premium'}}
];
let current = [];
document.getElementById('mode-oneway').onchange = () => {{ document.getElementById('return-date').disabled = true; }};
document.getElementById('mode-roundtrip').onchange = () => {{ document.getElementById('return-date').disabled = false; }};
function render(list) {{
  const box = document.getElementById('flight-results');
  box.innerHTML = list.map(f => `<article class="card flight-card" data-testid="flight-card">
    <strong class="airline">${{f.airline}}</strong> (<span class="flight-no">${{f.id}}</span>) ·
    <span class="dep-time">${{f.dep}}</span> - <span class="arr-time">${{f.arr}}</span> ·
    <span class="duration">${{f.dur}}</span> · <span class="fare-opt">${{f.fare}}</span> ·
    <span class="flight-price">₹${{f.price}}</span>
    <button type="button" class="select-fare" onclick="document.getElementById('login-modal').showModal()">View Fare</button>
  </article>`).join('');
}}
document.getElementById('search-flights').onclick = () => {{
  const dep = document.getElementById('depart-date').value;
  const ret = document.getElementById('return-date').value;
  const rt = document.getElementById('mode-roundtrip').checked;
  if (rt && ret < dep) {{ document.getElementById('search-status').textContent = 'Return date must be on or after departure'; render([]); return; }}
  current = [...FLIGHTS];
  document.getElementById('controls').classList.remove('hidden');
  document.getElementById('search-status').textContent = `${{document.getElementById('origin').value}} to ${{document.getElementById('destination').value}} (${{current.length}} flights)`;
  render(current);
}};
document.getElementById('apply-price-filter').onclick = () => {{
  const max = Number(document.getElementById('max-price').value);
  current = FLIGHTS.filter(f => f.price <= max);
  render(current);
}};
document.getElementById('sort-price-asc').onclick = () => {{ current.sort((a,b) => a.price - b.price); render(current); }};
document.getElementById('sort-price-desc').onclick = () => {{ current.sort((a,b) => b.price - a.price); render(current); }};
document.getElementById('close-login-modal').onclick = () => document.getElementById('login-modal').close();
</script></body></html>"""


@fixture_app.get("/flipkart/")
def flipkart_home():
    return """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Local Synthetic E-Commerce A</title>
<style>body{font-family:system-ui;margin:20px;} .banner{background:#fff3cd;padding:8px 12px;border:1px solid #d97706;margin-bottom:12px;}
.item{border:1px solid #ccc;padding:10px;margin:8px 0;}</style></head>
<body>
<div class="banner" id="fixture-banner">LOCAL SYNTHETIC FIXTURE — NOT LIVE FLIPKART</div>
<dialog id="promo-popup" open><p>Welcome to Synthetic Store A</p><button id="close-popup" type="button">Dismiss</button></dialog>
<input id="search-input" aria-label="Search products" placeholder="Search for wireless mouse">
<button id="search-btn" type="button">Search</button>
<ul id="suggestions"></ul>
<div>
  <select id="brand-filter" aria-label="Brand"><option value="">All Brands</option><option value="LogiSynth">LogiSynth</option><option value="AeroClick">AeroClick</option></select>
  <button id="sort-low" type="button">Price Low to High</button>
  <button id="clear-filter" type="button">Clear Filters</button>
</div>
<output id="result-summary">Ready</output>
<div id="catalog"></div>
<script>
const ITEMS = [
  {id:'m1', title:'LogiSynth Wireless Mouse Pro', brand:'LogiSynth', price:1299},
  {id:'m2', title:'AeroClick Wireless Mouse Lite', brand:'AeroClick', price:799},
  {id:'m3', title:'LogiSynth Silent Mouse', brand:'LogiSynth', price:999}
];
let list = [];
document.getElementById('close-popup').onclick = () => document.getElementById('promo-popup').close();
document.getElementById('search-input').oninput = e => {
  const q = e.target.value.trim().toLowerCase();
  document.getElementById('suggestions').innerHTML = q ? `<li class="suggestion">${q} wireless</li>` : '';
};
function draw() {
  const box = document.getElementById('catalog');
  if (!list.length) { document.getElementById('result-summary').textContent = 'No products found'; box.innerHTML = ''; return; }
  document.getElementById('result-summary').textContent = `${list.length} items found`;
  box.innerHTML = list.map(x => `<div class="item product-card"><a class="product-link" target="_blank" href="/flipkart/item/${x.id}">${x.title}</a> · <span class="brand">${x.brand}</span> · <span class="product-price">₹${x.price}</span></div>`).join('');
}
function runSearch() {
  const q = document.getElementById('search-input').value.trim().toLowerCase();
  const b = document.getElementById('brand-filter').value;
  list = ITEMS.filter(x => (!q || x.title.toLowerCase().includes(q)) && (!b || x.brand === b));
  draw();
}
document.getElementById('search-btn').onclick = runSearch;
document.getElementById('brand-filter').onchange = runSearch;
document.getElementById('sort-low').onclick = () => { list.sort((a,b) => a.price - b.price); draw(); };
document.getElementById('clear-filter').onclick = () => { document.getElementById('brand-filter').value = ''; runSearch(); };
</script></body></html>"""


@fixture_app.get("/flipkart/item/<item_id>")
def flipkart_item(item_id):
    return f"""<!doctype html><html><body><h1 id="item-title">Product {item_id}</h1><p id="stock-status">In Stock</p><a id="back-home" href="/flipkart/">Back</a></body></html>"""


@fixture_app.get("/amazon/")
def amazon_home():
    return """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Local Synthetic E-Commerce B</title>
<style>body{font-family:system-ui;margin:20px;} .banner{background:#fff3cd;padding:8px 12px;border:1px solid #d97706;margin-bottom:12px;}
.item{border:1px solid #ccc;padding:10px;margin:8px 0;}</style></head>
<body>
<div class="banner" id="fixture-banner">LOCAL SYNTHETIC FIXTURE — NOT LIVE AMAZON INDIA</div>
<input id="amz-search" aria-label="Search catalog" placeholder="stainless steel water bottle">
<button id="amz-go" type="button">Go</button>
<select id="material-filter" aria-label="Material"><option value="">All Materials</option><option value="Steel">Stainless Steel</option><option value="Copper">Copper</option></select>
<button id="amz-sort-asc" type="button">Sort Price Ascending</button>
<output id="amz-status">Ready</output>
<div id="amz-results"></div>
<script>
const PRODUCTS = [
  {id:'b1', name:'HydroSynth Stainless Steel Water Bottle 1L', material:'Steel', price:649, avail:'In Stock'},
  {id:'b2', name:'PureSynth Stainless Steel Water Bottle 750ml', material:'Steel', price:499, avail:'In Stock'},
  {id:'b3', name:'CopperCraft Water Bottle 1L', material:'Copper', price:899, avail:'In Stock'}
];
let cur = [];
function render() {
  const host = document.getElementById('amz-results');
  if (!cur.length) { document.getElementById('amz-status').textContent = 'No matching items'; host.innerHTML = ''; return; }
  document.getElementById('amz-status').textContent = `${cur.length} results`;
  host.innerHTML = cur.map(p => `<div class="item amz-card"><a class="amz-title" href="/amazon/dp/${p.id}">${p.name}</a> · <span class="amz-avail">${p.avail}</span> · <span class="amz-price">₹${p.price}</span></div>`).join('');
}
function filter() {
  const q = document.getElementById('amz-search').value.trim().toLowerCase();
  const m = document.getElementById('material-filter').value;
  cur = PRODUCTS.filter(p => (!q || p.name.toLowerCase().includes(q)) && (!m || p.material === m));
  render();
}
document.getElementById('amz-go').onclick = filter;
document.getElementById('material-filter').onchange = filter;
document.getElementById('amz-sort-asc').onclick = () => { cur.sort((a,b) => a.price - b.price); render(); };
</script></body></html>"""


@fixture_app.get("/amazon/dp/<asin>")
def amazon_detail(asin):
    return f"""<!doctype html><html><body><h1 id="dp-title">Item {asin}</h1><p id="dp-availability">In Stock</p><a id="dp-back" href="/amazon/">Back to Search</a></body></html>"""


@fixture_app.get("/login/")
def login_page():
    return """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Authorized Local Synthetic Login</title></head>
<body>
<div id="fixture-banner">LOCAL SYNTHETIC LOGIN FIXTURE</div>
<form method="POST" action="/login/auth">
  <input id="username" name="username" placeholder="Username">
  <input id="password" name="password" type="password" placeholder="Password">
  <button id="login-submit" type="submit">Sign In</button>
</form>
<output id="login-msg"></output>
</body></html>"""


@fixture_app.post("/login/auth")
def login_auth():
    user = request.form.get("username", "")
    pw = request.form.get("password", "")
    if user == _SYNTH_USER and pw == _SYNTH_PASS:
        tok = secrets.token_urlsafe(24)
        _SESSIONS.add(tok)
        resp = make_response(redirect("/login/dashboard", code=303))
        resp.set_cookie("synth_session", tok, httponly=True, path="/")
        return resp
    return make_response("Invalid credentials", 401)


@fixture_app.get("/login/dashboard")
def login_dashboard():
    tok = request.cookies.get("synth_session", "")
    if tok not in _SESSIONS:
        return make_response("Unauthorized", 401)
    return """<!doctype html><html><body><h1 id="dash-heading">Authenticated Synthetic Dashboard</h1>
<output id="session-state">Signed In</output>
<form method="POST" action="/login/logout"><button id="logout-btn" type="submit">Sign Out</button></form>
</body></html>"""


@fixture_app.post("/login/logout")
def login_logout():
    tok = request.cookies.get("synth_session", "")
    _SESSIONS.discard(tok)
    resp = make_response(redirect("/login/", code=303))
    resp.delete_cookie("synth_session", path="/")
    return resp


if __name__ == "__main__":
    fixture_app.run("127.0.0.1", 5102, debug=False)
