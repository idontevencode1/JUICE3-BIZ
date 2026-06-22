"""
NERV Global Intelligence Terminal — Combined App
Run:  python app.py  |  Open: http://localhost:5000
"""
import asyncio, os, logging, threading
from flask import Flask, jsonify, request, Response
from crawler import NewsNowCrawler, get_all_countries, get_regions
from cache import init_db, get_cached, set_cached, get_all_cached, cache_stats, CacheWarmer
import commodities_feed
import currencies_feed
import bonds_feed
import cds_feed
import calendar_feed

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")

app = Flask(__name__)
_crawler = None
_loop = asyncio.new_event_loop()
_warmer = None
GLOBE_HTML_PATH = os.path.join(os.path.dirname(__file__), "globe.html")

# ── MAGI analysis state ──────────────────────────────────────────────────────
_magi_lock    = threading.Lock()
_magi_pending = None

# Suppress noisy polling logs
class _QuietFilter(logging.Filter):
    def filter(self, record):
        return '/api/magi/pending' not in record.getMessage()
logging.getLogger('werkzeug').addFilter(_QuietFilter())

def _get_crawler():
    global _crawler
    if _crawler is None:
        _crawler = NewsNowCrawler(headless=True)
        _loop.run_until_complete(_crawler.start())
    return _crawler

def run_async(coro):
    return _loop.run_until_complete(coro)

_com_scrape_lock = threading.Lock()

def _scrape_commodities():
    """Fetcher handed to commodities_feed: run the TradingEconomics scrape on the app loop."""
    with _com_scrape_lock:
        return run_async(_get_crawler().crawl_commodities())

_cur_scrape_lock = threading.Lock()

def _scrape_currencies():
    """Fetcher handed to currencies_feed: run the TradingEconomics USD currency scrape on the app loop."""
    with _cur_scrape_lock:
        return run_async(_get_crawler().crawl_currencies())

_bonds_scrape_lock = threading.Lock()

def _scrape_bonds():
    """Fetcher handed to bonds_feed: run the TradingEconomics bond yields scrape on the app loop."""
    with _bonds_scrape_lock:
        return run_async(_get_crawler().crawl_bonds())

_cds_scrape_lock = threading.Lock()

def _scrape_cds():
    """Fetcher handed to cds_feed: run the World Government Bonds CDS scrape on the app loop."""
    with _cds_scrape_lock:
        return run_async(_get_crawler().crawl_cds())

_cal_scrape_lock = threading.Lock()

def _scrape_calendar():
    """Fetcher handed to calendar_feed: run the TradingEconomics calendar scrape on the app loop."""
    with _cal_scrape_lock:
        return run_async(_get_crawler().crawl_calendar())

def _start_warmer():
    global _warmer
    init_db()
    commodities_feed.init_commodities_db()
    commodities_feed.set_fetcher(_scrape_commodities)
    currencies_feed.init_currencies_db()
    currencies_feed.set_fetcher(_scrape_currencies)
    bonds_feed.init_bonds_db()
    bonds_feed.set_fetcher(_scrape_bonds)
    cds_feed.init_cds_db()
    cds_feed.set_fetcher(_scrape_cds)
    calendar_feed.init_calendar_db()
    calendar_feed.set_fetcher(_scrape_calendar)
    _warmer = CacheWarmer(
        crawler_factory = lambda: NewsNowCrawler(headless=True),
        countries       = get_all_countries(),
        interval_minutes= 30,
        delay_between_s = 3.0,
    )
    _warmer.start()


OLD_CPANEL_CSS = "#cpanel{background:var(--panel);border:1px solid var(--border);padding:12px;flex:1;position:relative;overflow:hidden;}"
NEW_CPANEL_CSS = "#cpanel{background:var(--panel);border:1px solid var(--border);padding:12px;flex:1;position:relative;overflow-y:auto;scrollbar-width:thin;scrollbar-color:var(--od) transparent;}"


def _extract_select_country(html):
    """Extract the original selectCountry function from globe.html at runtime."""
    marker = 'function selectCountry(name){'
    idx = html.find(marker)
    if idx == -1:
        return None
    depth = 0
    for i in range(idx, len(html)):
        if html[i] == '{':
            depth += 1
        elif html[i] == '}':
            depth -= 1
            if depth == 0:
                return html[idx:i+1]
    return None

# Key changes:
#  - button id="intel-btn" with data-n for the country name
#  - #intel-feed div appended after button
#  - NO inline onclick on the button — handled by event listener below
NEW_SELECT = """function selectCountry(name){
  selected=name;
  autoRotate=false;
  const f=byName[name];
  if(!f)return;
  document.getElementById('cname').textContent=name.toUpperCase();
  document.getElementById('creg').textContent='// '+f.region.toUpperCase()+' // NODE ACQUIRED';
  document.getElementById('cph').style.display='none';
  document.getElementById('cdata').innerHTML=
    '<div class="drow"><span>LATITUDE</span><span class="v">'+f.center[1].toFixed(2)+'°</span></div>'+
    '<div class="drow"><span>LONGITUDE</span><span class="v">'+f.center[0].toFixed(2)+'°</span></div>'+
    '<div class="drow"><span>REGION</span><span class="v">'+f.region.toUpperCase()+'</span></div>'+
    '<div class="drow"><span>TERRITORY</span><span class="v" style="color:var(--g)">CONFIRMED</span></div>'+
    '<div class="drow"><span>INTEL STATUS</span><span class="v" style="color:var(--a)">AVAILABLE</span></div>'+
    '<button class="abtn" id="intel-btn" data-country="'+name.replace(/"/g,'&quot;')+'">\u25b6 ACCESS INTEL FEED</button>'+
    '<div id="intel-feed"></div>';
  document.querySelectorAll('.cli').forEach(el=>el.classList.toggle('sel',el.dataset.name===name));
  flyTo(f.center[0],f.center[1]);
}"""


INTEL_SCRIPT = """
<style>
#intel-feed { margin-top:10px; }
.if-loading { display:flex;align-items:center;gap:8px;padding:10px 0;font-size:8px;color:var(--dim);letter-spacing:2px; }
.if-spin { width:14px;height:14px;border:1px solid rgba(255,102,0,.2);border-top-color:var(--o);border-radius:50%;animation:ifspin .8s linear infinite;flex-shrink:0; }
@keyframes ifspin { to { transform:rotate(360deg) } }
.if-err { font-size:8px;color:var(--r);letter-spacing:1px;padding:8px 0;line-height:2; }
.if-meta { font-size:7px;color:var(--dim);letter-spacing:1px;padding:6px 0 8px;border-top:1px solid rgba(255,102,0,.1);border-bottom:1px solid rgba(255,102,0,.1);margin-bottom:8px;display:flex;align-items:center;gap:8px; }
.if-meta span { color:var(--a); }
.if-reload { background:none;border:1px solid rgba(255,102,0,.2);color:var(--dim);font-family:'Share Tech Mono',monospace;font-size:7px;letter-spacing:1px;padding:2px 6px;cursor:pointer;margin-left:auto; }
.if-reload:hover { border-color:var(--o);color:var(--o); }
.icard { display:block;text-decoration:none;border-left:2px solid rgba(255,102,0,.2);padding:6px 0 6px 8px;margin-bottom:8px;transition:border-color .1s; }
.icard:hover { border-left-color:var(--o); }
.icard-title { font-size:10px;color:var(--txt);line-height:1.5;letter-spacing:.2px; }
.icard:hover .icard-title { color:var(--o); }
.icard-meta { display:flex;align-items:center;flex-wrap:wrap;gap:5px;margin-top:4px; }
.icard-source { font-size:7px;color:var(--a);letter-spacing:1px; }
.icard-time { font-size:7px;color:var(--dim);letter-spacing:1px; }
.icard-tags { display:flex;flex-wrap:wrap;gap:3px;margin-top:3px; }
.icard-tag { font-size:6px;padding:1px 4px;border:1px solid rgba(255,102,0,.18);color:var(--dim);letter-spacing:.8px;text-transform:uppercase; }
</style>

<script>
(function() {
  var NAME_MAP = {
    "United States of America": "United States",
    "Republic of Serbia": "Serbia",
    "Democratic Republic of the Congo": "DR Congo",
    "Republic of the Congo": "Republic of the Congo",
    "United Republic of Tanzania": "Tanzania",
    "Czechia": "Czech Republic",
    "Northern Cyprus": "Cyprus",
    "The Bahamas": "Bahamas",
    "Somaliland": "Somalia",
    "Swaziland": "Eswatini",
    "Macedonia": "North Macedonia"
  };

  function resolve(n) { return NAME_MAP[n] || n; }

  function esc(s) {
    var d = document.createElement('div');
    d.textContent = s || '';
    return d.innerHTML;
  }

  function loadFeed(countryName) {
    var feed = document.getElementById('intel-feed');
    if (!feed) return;

    feed.innerHTML = '<div class="if-loading"><div class="if-spin"></div><span>CRAWLING ' + esc(countryName.toUpperCase()) + '&#8230;</span></div>';

    var cp = document.getElementById('cpanel');
    if (cp) setTimeout(function() { cp.scrollTop = cp.scrollHeight; }, 60);

    fetch('/api/headlines/' + encodeURIComponent(resolve(countryName)) + '?max=25')
      .then(function(r) { return r.json(); })
      .then(function(data) {
        var feed = document.getElementById('intel-feed');
        if (!feed) return;

        if (data.error) {
          feed.innerHTML = '<div class="if-err">&#9888; ' + esc(data.error) + '</div>';
          return;
        }

        var hl = data.headlines || [];
        if (!hl.length) {
          feed.innerHTML = '<div class="if-err">NO HEADLINES FOUND</div>';
          return;
        }

        var html = '<div class="if-meta">'
          + '<span>' + hl.length + '</span>&nbsp;ITEMS'
          + '&nbsp;&middot;&nbsp;CRAWLED&nbsp;<span>' + new Date(data.crawled_at).toLocaleTimeString() + '</span>'
          + '<button class="if-reload" id="if-reload-btn">&#x21BA; REFRESH</button>'
          + '</div>';

        hl.forEach(function(h) {
          var tags = (h.topics || []).map(function(t) {
            return '<span class="icard-tag">' + esc(t) + '</span>';
          }).join('');

          html += '<a class="icard" href="' + (h.link || '#') + '" target="_blank" rel="noopener">'
            + '<div class="icard-title">' + esc(h.title) + '</div>'
            + '<div class="icard-meta">'
            + (h.source ? '<span class="icard-source">' + esc(h.source) + '</span>' : '')
            + (h.time   ? '<span class="icard-time">'   + esc(h.time)   + '</span>' : '')
            + '</div>'
            + (tags ? '<div class="icard-tags">' + tags + '</div>' : '')
            + '</a>';
        });

        feed.innerHTML = html;

        // Wire up refresh button — no inline onclick needed
        var reloadBtn = document.getElementById('if-reload-btn');
        if (reloadBtn) {
          reloadBtn.addEventListener('click', function() { loadFeed(countryName); });
        }

        if (cp) setTimeout(function() { cp.scrollTop = 300; }, 60);
      })
      .catch(function(e) {
        var feed = document.getElementById('intel-feed');
        if (feed) feed.innerHTML = '<div class="if-err">CONNECTION ERROR<br>' + esc(e.message) + '</div>';
      });
  }

  // Single delegated listener on document — catches the button no matter when it's created
  document.addEventListener('click', function(e) {
    var btn = e.target.closest('#intel-btn');
    if (btn) {
      loadFeed(btn.dataset.country);
    }
  });

  // Resume globe rotation when no country is selected
  var _origDeselect = window.deselectCountry;
  window.deselectCountry = function(){
    _origDeselect.apply(this, arguments);
    autoRotate = true;
  };

  // Fix: ensure country list clicks work via delegation
  var clist = document.getElementById('clist');
  if (clist) {
    clist.addEventListener('mousedown', function(e) {
      e.stopPropagation();
    }, true);
    clist.addEventListener('mouseup', function(e) {
      e.stopPropagation();
      var cli = e.target.closest('.cli');
      if (cli && cli.dataset.name) {
        selectCountry(cli.dataset.name);
      }
    }, true);
  }

})();
</script>
"""


MAGI_SCRIPT = '<script src="/magi-bridge.js"></script>'

SFX_SCRIPT = r"""<script>
(function(){
  var sfx = {
    country:  new Audio('/sfx/country.mp3'),
    deselect: new Audio('/sfx/deselect.mp3'),
    intel:    new Audio('/sfx/intel.mp3'),
    analyze:  new Audio('/sfx/analyze.mp3'),
    juice:    new Audio('/sfx/juice.mp3')
  };
  Object.values(sfx).forEach(function(a){ a.preload='auto'; a.volume=0.5; });

  function play(name){
    var a = sfx[name];
    if(!a){ console.warn('[SFX] Unknown:', name); return; }
    a.currentTime = 0;
    a.play().catch(function(e){ console.warn('[SFX] Play blocked:', name, e.message); });
  }

  // Expose globally so we can test from console: NERV_SFX.play('country')
  window.NERV_SFX = { play: play, sfx: sfx };

  // Hook selectCountry
  if(typeof selectCountry === 'function'){
    var _sc = selectCountry;
    selectCountry = function(name){
      console.log('[SFX] selectCountry called with:', name);
      play('country');
      return _sc.apply(this, arguments);
    };
    console.log('[SFX] Hooked selectCountry');
  } else { console.warn('[SFX] selectCountry not found'); }

  // Hook deselectCountry
  if(typeof deselectCountry === 'function'){
    var _dc = deselectCountry;
    deselectCountry = function(){
      play('deselect');
      return _dc.apply(this, arguments);
    };
    console.log('[SFX] Hooked deselectCountry');
  } else { console.warn('[SFX] deselectCountry not found'); }

  // Hook openMagi
  if(typeof openMagi === 'function'){
    var _om = openMagi;
    openMagi = function(){
      play('juice');
      return _om.apply(this, arguments);
    };
    console.log('[SFX] Hooked openMagi');
  } else { console.warn('[SFX] openMagi not found'); }

  // Hook closeMagi
  if(typeof closeMagi === 'function'){
    var _cm = closeMagi;
    closeMagi = function(){
      play('deselect');
      return _cm.apply(this, arguments);
    };
    console.log('[SFX] Hooked closeMagi');
  } else { console.warn('[SFX] closeMagi not found'); }

  // Intel feed button (dynamically created)
  document.addEventListener('click', function(e){
    var btn = e.target && e.target.closest ? e.target.closest('#intel-btn') : null;
    if(btn) play('intel');
  }, true);

  // Initiate analysis button
  document.addEventListener('click', function(e){
    if(e.target && e.target.id === 'magi-run' && !e.target.disabled) play('analyze');
  }, true);

  console.log('[SFX] All hooks registered');
  document.title = document.title + ' [SFX OK]';

  // Background ambient music — starts on first user interaction (autoplay policy)
  var bgMusic = new Audio('/sfx/bg_ambient.mp3');
  bgMusic.loop = true;
  bgMusic.volume = 0.15;
  bgMusic.preload = 'auto';
  var bgStarted = false;
  function startBG(){
    if(bgStarted) return;
    bgStarted = true;
    bgMusic.play().then(function(){
      console.log('[SFX] Background ambient started');
    }).catch(function(e){
      console.warn('[SFX] BG music blocked:', e.message);
      bgStarted = false;
    });
  }
  document.addEventListener('click', startBG, {once: false});
  document.addEventListener('keydown', startBG, {once: false});
  window.NERV_SFX.bgMusic = bgMusic;
})();
</script>"""




_SFX_DIR = os.path.dirname(os.path.abspath(__file__))
_SFX_DATA = {}
for _sfx_name in ['sfx_country.mp3', 'sfx_deselect.mp3', 'sfx_intel.mp3', 'sfx_analyze.mp3', 'sfx_juice.mp3', 'bg_ambient.mp3']:
    _sfx_path = os.path.join(_SFX_DIR, _sfx_name)
    if os.path.exists(_sfx_path):
        with open(_sfx_path, "rb") as _f:
            _SFX_DATA[_sfx_name] = _f.read()
        logging.info("[SFX] Loaded %s (%d bytes)", _sfx_name, len(_SFX_DATA[_sfx_name]))
    else:
        logging.warning("[SFX] Missing: %s", _sfx_path)

@app.route("/sfx/country.mp3")
def sfx_country():
    d = _SFX_DATA.get("sfx_country.mp3")
    return Response(d, mimetype="audio/mpeg") if d else ("not found", 404)

@app.route("/sfx/deselect.mp3")
def sfx_deselect():
    d = _SFX_DATA.get("sfx_deselect.mp3")
    return Response(d, mimetype="audio/mpeg") if d else ("not found", 404)

@app.route("/sfx/intel.mp3")
def sfx_intel():
    d = _SFX_DATA.get("sfx_intel.mp3")
    return Response(d, mimetype="audio/mpeg") if d else ("not found", 404)

@app.route("/sfx/analyze.mp3")
def sfx_analyze():
    d = _SFX_DATA.get("sfx_analyze.mp3")
    return Response(d, mimetype="audio/mpeg") if d else ("not found", 404)

@app.route("/sfx/juice.mp3")
def sfx_juice():
    d = _SFX_DATA.get("sfx_juice.mp3")
    return Response(d, mimetype="audio/mpeg") if d else ("not found", 404)

@app.route("/sfx/bg_ambient.mp3")
def sfx_bg():
    d = _SFX_DATA.get("bg_ambient.mp3")
    return Response(d, mimetype="audio/mpeg") if d else ("not found", 404)

@app.route("/juice3.jpg")
def serve_juice3():
    img_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "juice3.jpg")
    logging.info("[MAGI] Serving juice3.jpg from: %s (exists: %s)", img_path, os.path.exists(img_path))
    if not os.path.exists(img_path):
        return "juice3.jpg not found", 404
    with open(img_path, "rb") as f:
        return Response(f.read(), mimetype="image/jpeg")


CURRENCIES_SCRIPT = r"""
<style>
#cur-launch{position:relative;z-index:9000;
  background:var(--panel);border:1px solid var(--border);color:var(--o);
  font-family:'Share Tech Mono',monospace;font-size:9px;letter-spacing:2px;
  padding:6px 14px;cursor:pointer;text-transform:uppercase;transition:all .12s;}
#cur-launch:hover{border-color:var(--o);box-shadow:0 0 16px rgba(255,102,0,.12) inset;color:var(--a);}
#cur-launch .dot{color:var(--g);animation:blink 2s step-end infinite;}
#cur-overlay{position:fixed;inset:0;background:rgba(0,0,0,.78);z-index:9100;display:none;}
#cur-modal{position:fixed;top:50%;left:50%;transform:translate(-50%,-50%);z-index:9200;
  display:none;width:min(680px,95vw);max-height:86vh;background:var(--panel);
  border:1px solid var(--border);box-shadow:0 0 40px rgba(255,102,0,.08);
  font-family:'Share Tech Mono',monospace;flex-direction:column;overflow:hidden;}
#cur-modal .scan{position:absolute;inset:0;pointer-events:none;z-index:1;
  background:repeating-linear-gradient(0deg,rgba(255,60,0,.04) 0,rgba(255,60,0,.04) 1px,transparent 1px,transparent 4px);}
#cur-hdr{display:flex;align-items:center;gap:10px;padding:12px 14px;border-bottom:1px solid var(--border);position:relative;z-index:2;}
#cur-hdr h2{font-family:'Orbitron',sans-serif;font-size:12px;letter-spacing:3px;color:var(--o);margin:0;}
#cur-clock{margin-left:auto;font-size:11px;color:var(--g);letter-spacing:1px;font-variant-numeric:tabular-nums;}
#cur-clock .tz{color:var(--dim);font-size:7px;letter-spacing:1px;}
#cur-close{font-size:9px;color:var(--dim);letter-spacing:1px;cursor:pointer;padding:2px 6px;border:1px solid transparent;}
#cur-close:hover{color:var(--r);border-color:var(--r);}
#cur-ctrl{display:flex;flex-wrap:wrap;align-items:center;gap:6px;padding:8px 14px;border-bottom:1px solid rgba(255,102,0,.12);position:relative;z-index:2;}
.cur-seg{display:flex;border:1px solid var(--border);}
.cur-seg button{background:none;border:none;border-right:1px solid var(--border);color:var(--dim);
  font-family:'Share Tech Mono',monospace;font-size:8px;letter-spacing:1px;padding:4px 8px;cursor:pointer;text-transform:uppercase;}
.cur-seg button:last-child{border-right:none;}
.cur-seg button:hover{color:var(--o);}
.cur-seg button.on{background:rgba(255,102,0,.14);color:var(--a);}
#cur-refresh{background:none;border:1px solid var(--border);color:var(--dim);font-family:'Share Tech Mono',monospace;font-size:12px;line-height:1;padding:3px 8px;cursor:pointer;}
#cur-refresh:hover{color:var(--o);border-color:var(--o);}
#cur-refresh.spin{animation:ifspin .8s linear infinite;color:var(--o);}
#cur-meta{margin-left:auto;font-size:7px;color:var(--dim);letter-spacing:1px;text-align:right;}
#cur-meta .stale{color:var(--r);}
#cur-body{overflow-y:auto;padding:4px 14px 16px;position:relative;z-index:2;scrollbar-width:thin;scrollbar-color:var(--od) transparent;}
.cur-base{font-size:8px;letter-spacing:2px;color:var(--a);text-transform:uppercase;padding:10px 0 5px;
  border-bottom:1px solid rgba(255,102,0,.12);margin-bottom:3px;}
.cur-base .cnt{color:var(--dim);font-size:7px;margin-left:4px;}
</style>
<script>
(function(){
  'use strict';
  var FILT='ALL', MODE='default', _cache=null, _tick=null;
  var MAJORS=['USDEUR','USDJPY','USDGBP','USDCHF','USDCAD','USDAUD','USDNZD','USDCNY'];

  function esc(s){var d=document.createElement('div');d.textContent=(s==null?'':s);return d.innerHTML;}
  function sfx(n){try{if(window.NERV_SFX)window.NERV_SFX.play(n);}catch(e){}}
  function pnum(v){var n=parseFloat((''+(v||'')).replace(/[^0-9.\-]/g,''));return isNaN(n)?0:n;}
  function sign(v){if(v==null||v==='')return 'flat';var n=pnum(v);return n>0?'pos':(n<0?'neg':'flat');}
  function pct(v){if(!v)return '\u2014';var n=pnum(v);return (n>0?'+':'')+v;}
  function tzAbbr(){try{var s=new Date().toLocaleTimeString('en-US',{timeZoneName:'short'});var m=s.match(/[A-Z]{2,5}$|GMT[+-]\d+$/);return m?m[0]:'';}catch(e){return '';}}
  function pretty(pair){ // USDJPY -> USD/JPY
    return (pair&&pair.length===6)?(pair.slice(0,3)+'/'+pair.slice(3)):pair;
  }

  var launch=document.createElement('button');
  launch.id='cur-launch';launch.innerHTML='<span class="dot">\u25cf</span> &nbsp;CURRENCIES';
  var overlay=document.createElement('div');overlay.id='cur-overlay';
  var modal=document.createElement('div');modal.id='cur-modal';
  modal.innerHTML=
    '<div class="scan"></div>'+
    '<div id="cur-hdr"><h2>USD FX // LIVE RATES</h2><span id="cur-clock"></span><span id="cur-close">\u2715 CLOSE</span></div>'+
    '<div id="cur-ctrl">'+
      '<div class="cur-seg" id="cur-filt">'+
        '<button data-f="ALL" class="on">ALL</button>'+
        '<button data-f="MAJORS">MAJORS</button>'+
      '</div>'+
      '<div class="cur-seg" id="cur-mode">'+
        '<button data-m="default" class="on">LIST</button>'+
        '<button data-m="gainers">GAINERS</button>'+
        '<button data-m="losers">LOSERS</button>'+
      '</div>'+
      '<button id="cur-refresh" title="Force fresh scrape">\u21bb</button>'+
      '<span id="cur-meta"></span>'+
    '</div>'+
    '<div id="cur-body"></div>';
  (function(){var bar=document.getElementById('nerv-launchbar');if(!bar){bar=document.createElement('div');bar.id='nerv-launchbar';document.body.appendChild(bar);}bar.appendChild(launch);})();
  document.body.appendChild(overlay);document.body.appendChild(modal);

  var body=modal.querySelector('#cur-body');
  var meta=modal.querySelector('#cur-meta');

  function tickClock(){var d=new Date();var t=('0'+d.getHours()).slice(-2)+':'+('0'+d.getMinutes()).slice(-2)+':'+('0'+d.getSeconds()).slice(-2);
    var c=document.getElementById('cur-clock');if(c)c.innerHTML=t+' <span class="tz">'+esc(tzAbbr())+'</span>';}
  function startTick(){if(_tick)return;tickClock();_tick=setInterval(tickClock,1000);}
  function stopTick(){if(_tick){clearInterval(_tick);_tick=null;}}

  function open(){overlay.style.display='block';modal.style.display='flex';sfx('intel');startTick();load();}
  function close(){overlay.style.display='none';modal.style.display='none';sfx('deselect');stopTick();}
  launch.addEventListener('click',open);
  overlay.addEventListener('click',close);
  modal.querySelector('#cur-close').addEventListener('click',close);
  document.addEventListener('keydown',function(e){if(e.key==='Escape'&&modal.style.display==='flex')close();});

  modal.querySelector('#cur-filt').addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;
    FILT=b.dataset.f;this.querySelectorAll('button').forEach(function(x){x.classList.toggle('on',x===b);});render(_cache);});
  modal.querySelector('#cur-mode').addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;
    MODE=b.dataset.m;this.querySelectorAll('button').forEach(function(x){x.classList.toggle('on',x===b);});render(_cache);});
  modal.querySelector('#cur-refresh').addEventListener('click',function(){this.classList.add('spin');load(true);});

  function load(force){
    body.innerHTML='<div class="com-loading"><div class="com-spin"></div><span>SCRAPING USD RATES\u2026</span></div>';
    fetch('/api/currencies'+(force?'?force=1':''))
      .then(function(r){return r.json();})
      .then(function(data){_cache=data;render(data);})
      .catch(function(e){body.innerHTML='<div class="com-err">\u26a0 FEED UNREACHABLE<br>'+esc(e.message)+'</div>';})
      .then(function(){var rb=document.getElementById('cur-refresh');if(rb)rb.classList.remove('spin');});
  }

  function tf(label,v){return '<span>'+label+' <b class="'+sign(v)+'">'+(v?esc(v):'\u2014')+'</b></span>';}
  function rowHTML(it){
    return '<div class="com-row">'+
      '<div class="com-top">'+
        '<div class="com-name"><b>'+esc(pretty(it.name))+'</b></div>'+
        '<div class="com-price">'+esc(it.price)+'</div>'+
        '<div class="com-chg '+sign(it.pct)+'">'+pct(it.pct)+'</div>'+
      '</div>'+
      '<div class="com-tf">'+tf('W',it.weekly)+tf('M',it.monthly)+tf('YTD',it.ytd)+tf('Y',it.yoy)+
        '<span class="com-date">'+esc(it.date)+'</span></div>'+
    '</div>';
  }

  function render(data){
    if(!data)return;
    var bits=[];
    if(data.fetched_at){var age=data.age_s==null?'?':(data.age_s<90?data.age_s+'s':Math.round(data.age_s/60)+'m');bits.push('UPDATED '+age+' AGO');}
    if(data.stale)bits.push('<span class="stale">STALE'+(data.error?' \u2014 '+esc((''+data.error).slice(0,36)):'')+'</span>');
    meta.innerHTML=bits.join(' &middot; ');

    var items=[];
    (data.groups||[]).forEach(function(g){g.items.forEach(function(it){
      if(it.sovereign===false)return;                 // crypto / stablecoins (…:cur)
      if((it.url||'').indexOf(':cur')>=0)return;       // fallback for older cached data
      items.push(it);
    });});
    if(FILT==='MAJORS')items=items.filter(function(it){return MAJORS.indexOf((it.name||'').toUpperCase())>=0;});

    if(MODE==='gainers'){items=items.filter(function(it){return pnum(it.pct)>0;}).sort(function(a,b){return pnum(b.pct)-pnum(a.pct);});}
    else if(MODE==='losers'){items=items.filter(function(it){return pnum(it.pct)<0;}).sort(function(a,b){return pnum(a.pct)-pnum(b.pct);});}

    if(!items.length){body.innerHTML='<div class="com-empty">NO MATCHES</div>';return;}

    var label=(FILT==='MAJORS'?'MAJORS':'USD CROSSES')+(MODE!=='default'?' \u00b7 '+MODE.toUpperCase():'');
    var html='<div class="cur-base">'+esc(label)+'<span class="cnt">'+items.length+'</span></div>';
    items.forEach(function(it){html+=rowHTML(it);});
    body.innerHTML=html;
    body.scrollTop=0;
  }

  console.log('[CUR] USD currency panel loaded (TradingEconomics base=usd)');
})();
</script>"""



BONDS_SCRIPT = r"""
<style>
#bonds-launch{position:relative;z-index:9000;
  background:var(--panel);border:1px solid var(--border);color:var(--o);
  font-family:'Share Tech Mono',monospace;font-size:9px;letter-spacing:2px;
  padding:6px 14px;cursor:pointer;text-transform:uppercase;transition:all .12s;}
#bonds-launch:hover{border-color:var(--o);box-shadow:0 0 16px rgba(255,102,0,.12) inset;color:var(--a);}
#bonds-launch .dot{color:var(--g);animation:blink 2s step-end infinite;}
#bonds-overlay{position:fixed;inset:0;background:rgba(0,0,0,.78);z-index:9100;display:none;}
#bonds-modal{position:fixed;top:50%;left:50%;transform:translate(-50%,-50%);z-index:9200;
  display:none;width:min(700px,95vw);max-height:86vh;background:var(--panel);
  border:1px solid var(--border);box-shadow:0 0 40px rgba(255,102,0,.08);
  font-family:'Share Tech Mono',monospace;flex-direction:column;overflow:hidden;}
#bonds-modal .scan{position:absolute;inset:0;pointer-events:none;z-index:1;
  background:repeating-linear-gradient(0deg,rgba(255,60,0,.04) 0,rgba(255,60,0,.04) 1px,transparent 1px,transparent 4px);}
#bonds-hdr{display:flex;align-items:center;gap:10px;padding:12px 14px;border-bottom:1px solid var(--border);position:relative;z-index:2;}
#bonds-hdr h2{font-family:'Orbitron',sans-serif;font-size:12px;letter-spacing:3px;color:var(--o);margin:0;}
#bonds-clock{margin-left:auto;font-size:11px;color:var(--g);letter-spacing:1px;font-variant-numeric:tabular-nums;}
#bonds-clock .tz{color:var(--dim);font-size:7px;letter-spacing:1px;}
#bonds-close{font-size:9px;color:var(--dim);letter-spacing:1px;cursor:pointer;padding:2px 6px;border:1px solid transparent;}
#bonds-close:hover{color:var(--r);border-color:var(--r);}
#bonds-ctrl{display:flex;flex-wrap:wrap;align-items:center;gap:6px;padding:8px 14px;border-bottom:1px solid rgba(255,102,0,.12);position:relative;z-index:2;}
#bonds-regions{display:flex;flex-wrap:wrap;gap:4px;}
#bonds-regions button{background:none;border:1px solid var(--border);color:var(--dim);font-family:'Share Tech Mono',monospace;
  font-size:7px;letter-spacing:1px;padding:3px 7px;cursor:pointer;text-transform:uppercase;}
#bonds-regions button:hover{color:var(--o);}
#bonds-regions button.on{background:rgba(255,102,0,.14);color:var(--a);}
.bonds-seg{display:flex;border:1px solid var(--border);}
.bonds-seg button{background:none;border:none;border-right:1px solid var(--border);color:var(--dim);
  font-family:'Share Tech Mono',monospace;font-size:8px;letter-spacing:1px;padding:4px 8px;cursor:pointer;text-transform:uppercase;}
.bonds-seg button:last-child{border-right:none;}
.bonds-seg button:hover{color:var(--o);}
.bonds-seg button.on{background:rgba(255,102,0,.14);color:var(--a);}
#bonds-refresh{background:none;border:1px solid var(--border);color:var(--dim);font-family:'Share Tech Mono',monospace;font-size:12px;line-height:1;padding:3px 8px;cursor:pointer;}
#bonds-refresh:hover{color:var(--o);border-color:var(--o);}
#bonds-refresh.spin{animation:ifspin .8s linear infinite;color:var(--o);}
#bonds-meta{margin-left:auto;font-size:7px;color:var(--dim);letter-spacing:1px;text-align:right;}
#bonds-meta .stale{color:var(--r);}
#bonds-body{overflow-y:auto;padding:4px 14px 16px;position:relative;z-index:2;scrollbar-width:thin;scrollbar-color:var(--od) transparent;}
.bonds-head{font-size:8px;letter-spacing:2px;color:var(--a);text-transform:uppercase;padding:10px 0 5px;
  border-bottom:1px solid rgba(255,102,0,.12);margin-bottom:3px;}
.bonds-head .cnt{color:var(--dim);font-size:7px;margin-left:4px;}
.bonds-yield{font-size:11px;color:#fff;letter-spacing:.5px;font-variant-numeric:tabular-nums;min-width:64px;text-align:right;}
</style>
<script>
(function(){
  'use strict';
  var REGION=null, MODE='list', _cache=null, _tick=null;

  function esc(s){var d=document.createElement('div');d.textContent=(s==null?'':s);return d.innerHTML;}
  function sfx(n){try{if(window.NERV_SFX)window.NERV_SFX.play(n);}catch(e){}}
  function pnum(v){var n=parseFloat((''+(v||'')).replace(/[^0-9.\-]/g,''));return isNaN(n)?0:n;}
  function sign(v){if(v==null||v==='')return 'flat';var n=pnum(v);return n>0?'pos':(n<0?'neg':'flat');}
  function tzAbbr(){try{var s=new Date().toLocaleTimeString('en-US',{timeZoneName:'short'});var m=s.match(/[A-Z]{2,5}$|GMT[+-]\d+$/);return m?m[0]:'';}catch(e){return '';}}
  function shortRegion(c){var s=(c||'').replace(/10Y/i,'').trim().toUpperCase();return s==='AMERICA'?'AMERICAS':s;}
  function bps(day,dir){var b=Math.round(Math.abs(pnum(day))*100*10)/10;
    var s=dir==='up'?'+':(dir==='down'?'\u2212':'');return s+b+'bp';}

  var launch=document.createElement('button');
  launch.id='bonds-launch';launch.innerHTML='<span class="dot">\u25cf</span> &nbsp;BONDS';
  var overlay=document.createElement('div');overlay.id='bonds-overlay';
  var modal=document.createElement('div');modal.id='bonds-modal';
  modal.innerHTML=
    '<div class="scan"></div>'+
    '<div id="bonds-hdr"><h2>SOVEREIGN 10Y YIELDS</h2><span id="bonds-clock"></span><span id="bonds-close">\u2715 CLOSE</span></div>'+
    '<div id="bonds-ctrl">'+
      '<div id="bonds-regions"></div>'+
      '<div class="bonds-seg" id="bonds-mode">'+
        '<button data-m="list" class="on">LIST</button>'+
        '<button data-m="high">HIGH</button>'+
        '<button data-m="low">LOW</button>'+
      '</div>'+
      '<button id="bonds-refresh" title="Force fresh scrape">\u21bb</button>'+
      '<span id="bonds-meta"></span>'+
    '</div>'+
    '<div id="bonds-body"></div>';
  (function(){var bar=document.getElementById('nerv-launchbar');if(!bar){bar=document.createElement('div');bar.id='nerv-launchbar';document.body.appendChild(bar);}bar.appendChild(launch);})();
  document.body.appendChild(overlay);document.body.appendChild(modal);

  var body=modal.querySelector('#bonds-body');
  var meta=modal.querySelector('#bonds-meta');
  var regbar=modal.querySelector('#bonds-regions');

  function tickClock(){var d=new Date();var t=('0'+d.getHours()).slice(-2)+':'+('0'+d.getMinutes()).slice(-2)+':'+('0'+d.getSeconds()).slice(-2);
    var c=document.getElementById('bonds-clock');if(c)c.innerHTML=t+' <span class="tz">'+esc(tzAbbr())+'</span>';}
  function startTick(){if(_tick)return;tickClock();_tick=setInterval(tickClock,1000);}
  function stopTick(){if(_tick){clearInterval(_tick);_tick=null;}}

  function open(){overlay.style.display='block';modal.style.display='flex';sfx('intel');startTick();load();}
  function close(){overlay.style.display='none';modal.style.display='none';sfx('deselect');stopTick();}
  launch.addEventListener('click',open);
  overlay.addEventListener('click',close);
  modal.querySelector('#bonds-close').addEventListener('click',close);
  document.addEventListener('keydown',function(e){if(e.key==='Escape'&&modal.style.display==='flex')close();});

  regbar.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;REGION=b.dataset.r;render(_cache);});
  modal.querySelector('#bonds-mode').addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;
    MODE=b.dataset.m;this.querySelectorAll('button').forEach(function(x){x.classList.toggle('on',x===b);});render(_cache);});
  modal.querySelector('#bonds-refresh').addEventListener('click',function(){this.classList.add('spin');load(true);});

  function load(force){
    body.innerHTML='<div class="com-loading"><div class="com-spin"></div><span>SCRAPING BOND YIELDS\u2026</span></div>';
    fetch('/api/bonds'+(force?'?force=1':''))
      .then(function(r){return r.json();})
      .then(function(data){_cache=data;render(data);})
      .catch(function(e){body.innerHTML='<div class="com-err">\u26a0 FEED UNREACHABLE<br>'+esc(e.message)+'</div>';})
      .then(function(){var rb=document.getElementById('bonds-refresh');if(rb)rb.classList.remove('spin');});
  }

  function tf(label,v){return '<span>'+label+' <b class="'+sign(v)+'">'+(v?esc(v):'\u2014')+'</b></span>';}
  function rowHTML(it){
    var dcls=it.day_dir==='up'?'pos':(it.day_dir==='down'?'neg':'flat');
    return '<div class="com-row">'+
      '<div class="com-top">'+
        '<div class="com-name"><b>'+esc(it.name)+'</b></div>'+
        '<div class="bonds-yield">'+esc(it.yld)+'%</div>'+
        '<div class="com-chg '+dcls+'">'+bps(it.day,it.day_dir)+'</div>'+
      '</div>'+
      '<div class="com-tf">'+tf('W',it.weekly)+tf('M',it.monthly)+tf('YTD',it.ytd)+tf('Y',it.yoy)+
        '<span class="com-date">'+esc(it.date)+'</span></div>'+
    '</div>';
  }

  function render(data){
    if(!data)return;
    var bits=[];
    if(data.fetched_at){var age=data.age_s==null?'?':(data.age_s<90?data.age_s+'s':Math.round(data.age_s/60)+'m');bits.push('UPDATED '+age+' AGO');}
    if(data.stale)bits.push('<span class="stale">STALE'+(data.error?' \u2014 '+esc((''+data.error).slice(0,36)):'')+'</span>');
    meta.innerHTML=bits.join(' &middot; ');

    var groups=data.groups||[];
    if(!groups.length){body.innerHTML='<div class="com-empty">NO BOND DATA</div>';return;}
    var regions=groups.map(function(g){return g.category;});
    if(REGION===null||regions.indexOf(REGION)<0)REGION=regions[0];
    regbar.innerHTML=regions.map(function(c){return '<button data-r="'+esc(c)+'"'+(c===REGION?' class="on"':'')+'>'+esc(shortRegion(c))+'</button>';}).join('');

    var grp=groups.filter(function(g){return g.category===REGION;})[0]||groups[0];
    var items=grp.items.slice();
    if(MODE==='high')items.sort(function(a,b){return pnum(b.yld)-pnum(a.yld);});
    else if(MODE==='low')items.sort(function(a,b){return pnum(a.yld)-pnum(b.yld);});

    var html='<div class="bonds-head">'+esc(shortRegion(grp.category))+' \u2014 10Y GOVT<span class="cnt">'+items.length+'</span></div>';
    items.forEach(function(it){html+=rowHTML(it);});
    body.innerHTML=html;
    body.scrollTop=0;
  }

  console.log('[BONDS] Sovereign yields panel loaded (TradingEconomics)');
})();
</script>"""



CDS_SCRIPT = r"""
<style>
#cds-launch{position:relative;z-index:9000;
  background:var(--panel);border:1px solid var(--border);color:var(--o);
  font-family:'Share Tech Mono',monospace;font-size:9px;letter-spacing:2px;
  padding:6px 14px;cursor:pointer;text-transform:uppercase;transition:all .12s;}
#cds-launch:hover{border-color:var(--o);box-shadow:0 0 16px rgba(255,102,0,.12) inset;color:var(--a);}
#cds-launch .dot{color:var(--g);animation:blink 2s step-end infinite;}
#cds-overlay{position:fixed;inset:0;background:rgba(0,0,0,.78);z-index:9100;display:none;}
#cds-modal{position:fixed;top:50%;left:50%;transform:translate(-50%,-50%);z-index:9200;
  display:none;width:min(680px,95vw);max-height:86vh;background:var(--panel);
  border:1px solid var(--border);box-shadow:0 0 40px rgba(255,102,0,.08);
  font-family:'Share Tech Mono',monospace;flex-direction:column;overflow:hidden;}
#cds-modal .scan{position:absolute;inset:0;pointer-events:none;z-index:1;
  background:repeating-linear-gradient(0deg,rgba(255,60,0,.04) 0,rgba(255,60,0,.04) 1px,transparent 1px,transparent 4px);}
#cds-hdr{display:flex;align-items:center;gap:10px;padding:12px 14px;border-bottom:1px solid var(--border);position:relative;z-index:2;}
#cds-hdr h2{font-family:'Orbitron',sans-serif;font-size:12px;letter-spacing:3px;color:var(--o);margin:0;}
#cds-clock{margin-left:auto;font-size:11px;color:var(--g);letter-spacing:1px;font-variant-numeric:tabular-nums;}
#cds-clock .tz{color:var(--dim);font-size:7px;letter-spacing:1px;}
#cds-close{font-size:9px;color:var(--dim);letter-spacing:1px;cursor:pointer;padding:2px 6px;border:1px solid transparent;}
#cds-close:hover{color:var(--r);border-color:var(--r);}
#cds-ctrl{display:flex;flex-wrap:wrap;align-items:center;gap:6px;padding:8px 14px;border-bottom:1px solid rgba(255,102,0,.12);position:relative;z-index:2;}
.cds-seg{display:flex;border:1px solid var(--border);}
.cds-seg button{background:none;border:none;border-right:1px solid var(--border);color:var(--dim);
  font-family:'Share Tech Mono',monospace;font-size:8px;letter-spacing:1px;padding:4px 8px;cursor:pointer;text-transform:uppercase;}
.cds-seg button:last-child{border-right:none;}
.cds-seg button:hover{color:var(--o);}
.cds-seg button.on{background:rgba(255,102,0,.14);color:var(--a);}
#cds-refresh{background:none;border:1px solid var(--border);color:var(--dim);font-family:'Share Tech Mono',monospace;font-size:12px;line-height:1;padding:3px 8px;cursor:pointer;}
#cds-refresh:hover{color:var(--o);border-color:var(--o);}
#cds-refresh.spin{animation:ifspin .8s linear infinite;color:var(--o);}
#cds-meta{margin-left:auto;font-size:7px;color:var(--dim);letter-spacing:1px;text-align:right;}
#cds-meta .stale{color:var(--r);}
#cds-body{overflow-y:auto;padding:4px 14px 16px;position:relative;z-index:2;scrollbar-width:thin;scrollbar-color:var(--od) transparent;}
.cds-head{font-size:8px;letter-spacing:2px;color:var(--a);text-transform:uppercase;padding:10px 0 5px;
  border-bottom:1px solid rgba(255,102,0,.12);margin-bottom:3px;}
.cds-head .cnt{color:var(--dim);font-size:7px;margin-left:4px;}
.cds-spread{font-size:12px;letter-spacing:.5px;font-variant-numeric:tabular-nums;min-width:78px;text-align:right;}
.cds-spread .bp{font-size:7px;color:var(--dim);margin-left:2px;}
.cds-rating{font-size:7px;color:var(--o);border:1px solid var(--border);padding:0 4px;letter-spacing:1px;}
.cds-mid{color:var(--a);}
</style>
<script>
(function(){
  'use strict';
  var MODE='risk', _cache=null, _tick=null;

  function esc(s){var d=document.createElement('div');d.textContent=(s==null?'':s);return d.innerHTML;}
  function sfx(n){try{if(window.NERV_SFX)window.NERV_SFX.play(n);}catch(e){}}
  function pnum(v){var n=parseFloat((''+(v||'')).replace(/[, ]/g,'').replace(/[^0-9.\-]/g,''));return isNaN(n)?0:n;}
  function sign(v){if(v==null||v==='')return 'flat';var n=pnum(v);return n>0?'neg':(n<0?'pos':'flat');} // CDS up = worse
  function tier(cds){var n=pnum(cds);if(n<=0)return 'flat';if(n<100)return 'pos';if(n<300)return 'cds-mid';return 'neg';}
  function tzAbbr(){try{var s=new Date().toLocaleTimeString('en-US',{timeZoneName:'short'});var m=s.match(/[A-Z]{2,5}$|GMT[+-]\d+$/);return m?m[0]:'';}catch(e){return '';}}

  var launch=document.createElement('button');
  launch.id='cds-launch';launch.innerHTML='<span class="dot">\u25cf</span> &nbsp;CDS';
  var overlay=document.createElement('div');overlay.id='cds-overlay';
  var modal=document.createElement('div');modal.id='cds-modal';
  modal.innerHTML=
    '<div class="scan"></div>'+
    '<div id="cds-hdr"><h2>SOVEREIGN CDS // 5Y</h2><span id="cds-clock"></span><span id="cds-close">\u2715 CLOSE</span></div>'+
    '<div id="cds-ctrl">'+
      '<div class="cds-seg" id="cds-mode">'+
        '<button data-m="risk" class="on">RISKIEST</button>'+
        '<button data-m="safe">SAFEST</button>'+
        '<button data-m="az">A\u2013Z</button>'+
      '</div>'+
      '<button id="cds-refresh" title="Force fresh scrape">\u21bb</button>'+
      '<span id="cds-meta"></span>'+
    '</div>'+
    '<div id="cds-body"></div>';
  (function(){var bar=document.getElementById('nerv-launchbar');if(!bar){bar=document.createElement('div');bar.id='nerv-launchbar';document.body.appendChild(bar);}bar.appendChild(launch);})();
  document.body.appendChild(overlay);document.body.appendChild(modal);

  var body=modal.querySelector('#cds-body');
  var meta=modal.querySelector('#cds-meta');

  function tickClock(){var d=new Date();var t=('0'+d.getHours()).slice(-2)+':'+('0'+d.getMinutes()).slice(-2)+':'+('0'+d.getSeconds()).slice(-2);
    var c=document.getElementById('cds-clock');if(c)c.innerHTML=t+' <span class="tz">'+esc(tzAbbr())+'</span>';}
  function startTick(){if(_tick)return;tickClock();_tick=setInterval(tickClock,1000);}
  function stopTick(){if(_tick){clearInterval(_tick);_tick=null;}}

  function open(){overlay.style.display='block';modal.style.display='flex';sfx('intel');startTick();load();}
  function close(){overlay.style.display='none';modal.style.display='none';sfx('deselect');stopTick();}
  launch.addEventListener('click',open);
  overlay.addEventListener('click',close);
  modal.querySelector('#cds-close').addEventListener('click',close);
  document.addEventListener('keydown',function(e){if(e.key==='Escape'&&modal.style.display==='flex')close();});

  modal.querySelector('#cds-mode').addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;
    MODE=b.dataset.m;this.querySelectorAll('button').forEach(function(x){x.classList.toggle('on',x===b);});render(_cache);});
  modal.querySelector('#cds-refresh').addEventListener('click',function(){this.classList.add('spin');load(true);});

  function load(force){
    body.innerHTML='<div class="com-loading"><div class="com-spin"></div><span>SCRAPING SOVEREIGN CDS\u2026</span></div>';
    fetch('/api/cds'+(force?'?force=1':''))
      .then(function(r){return r.json();})
      .then(function(data){_cache=data;render(data);})
      .catch(function(e){body.innerHTML='<div class="com-err">\u26a0 FEED UNREACHABLE<br>'+esc(e.message)+'</div>';})
      .then(function(){var rb=document.getElementById('cds-refresh');if(rb)rb.classList.remove('spin');});
  }

  function rowHTML(it){
    var sub=[];
    if(it.pd)     sub.push('<span>PD <b class="'+tier(it.cds)+'">'+esc(it.pd)+'</b></span>');
    if(it.var1m)  sub.push('<span>1M <b class="'+sign(it.var1m)+'">'+esc(it.var1m)+'</b></span>');
    if(it.var6m)  sub.push('<span>6M <b class="'+sign(it.var6m)+'">'+esc(it.var6m)+'</b></span>');
    if(it.date)   sub.push('<span class="com-date">'+esc(it.date)+'</span>');
    return '<div class="com-row">'+
      '<div class="com-top">'+
        '<div class="com-name"><b>'+esc(it.country)+'</b></div>'+
        '<div class="cds-spread '+tier(it.cds)+'">'+esc(it.cds)+'<span class="bp">bps</span></div>'+
      '</div>'+
      (sub.length?'<div class="com-tf">'+sub.join('')+'</div>':'')+
    '</div>';
  }

  function render(data){
    if(!data)return;
    var bits=[];
    if(data.fetched_at){var age=data.age_s==null?'?':(data.age_s<90?data.age_s+'s':Math.round(data.age_s/60)+'m');bits.push('UPDATED '+age+' AGO');}
    if(data.stale)bits.push('<span class="stale">STALE'+(data.error?' \u2014 '+esc((''+data.error).slice(0,36)):'')+'</span>');
    meta.innerHTML=bits.join(' &middot; ');

    var items=(data.items||[]).slice();
    if(!items.length){body.innerHTML='<div class="com-empty">NO CDS DATA</div>';return;}

    if(MODE==='risk')items.sort(function(a,b){return pnum(b.cds)-pnum(a.cds);});
    else if(MODE==='safe')items.sort(function(a,b){return pnum(a.cds)-pnum(b.cds);});
    else if(MODE==='az')items.sort(function(a,b){return (a.country||'').localeCompare(b.country||'');});

    var label=MODE==='risk'?'HIGHEST RISK':(MODE==='safe'?'LOWEST RISK':'ALPHABETICAL');
    var html='<div class="cds-head">'+label+' \u2014 5Y CDS SPREAD<span class="cnt">'+items.length+'</span></div>';
    items.forEach(function(it){html+=rowHTML(it);});
    body.innerHTML=html;body.scrollTop=0;
  }

  console.log('[CDS] Sovereign CDS panel loaded (World Government Bonds)');
})();
</script>"""



CALENDAR_SCRIPT = r"""
<style>
#cal-launch{position:relative;z-index:9000;
  background:var(--panel);border:1px solid var(--border);color:var(--o);
  font-family:'Share Tech Mono',monospace;font-size:9px;letter-spacing:2px;
  padding:6px 14px;cursor:pointer;text-transform:uppercase;transition:all .12s;}
#cal-launch:hover{border-color:var(--o);box-shadow:0 0 16px rgba(255,102,0,.12) inset;color:var(--a);}
#cal-launch .dot{color:var(--g);animation:blink 2s step-end infinite;}
#cal-overlay{position:fixed;inset:0;background:rgba(0,0,0,.78);z-index:9100;display:none;}
#cal-modal{position:fixed;top:50%;left:50%;transform:translate(-50%,-50%);z-index:9200;
  display:none;width:min(760px,96vw);max-height:88vh;background:var(--panel);
  border:1px solid var(--border);box-shadow:0 0 40px rgba(255,102,0,.08);
  font-family:'Share Tech Mono',monospace;flex-direction:column;overflow:hidden;}
#cal-modal .scan{position:absolute;inset:0;pointer-events:none;z-index:1;
  background:repeating-linear-gradient(0deg,rgba(255,60,0,.04) 0,rgba(255,60,0,.04) 1px,transparent 1px,transparent 4px);}
#cal-hdr{display:flex;align-items:center;gap:10px;padding:12px 14px;border-bottom:1px solid var(--border);position:relative;z-index:2;}
#cal-hdr h2{font-family:'Orbitron',sans-serif;font-size:12px;letter-spacing:3px;color:var(--o);margin:0;}
#cal-clock{margin-left:auto;font-size:11px;color:var(--g);letter-spacing:1px;font-variant-numeric:tabular-nums;}
#cal-clock .tz{color:var(--dim);font-size:7px;letter-spacing:1px;}
#cal-close{font-size:9px;color:var(--dim);letter-spacing:1px;cursor:pointer;padding:2px 6px;border:1px solid transparent;}
#cal-close:hover{color:var(--r);border-color:var(--r);}
#cal-ctrl{display:flex;flex-wrap:wrap;align-items:center;gap:6px;padding:8px 14px;border-bottom:1px solid rgba(255,102,0,.12);position:relative;z-index:2;}
.cal-seg{display:flex;border:1px solid var(--border);}
.cal-seg button{background:none;border:none;border-right:1px solid var(--border);color:var(--dim);
  font-family:'Share Tech Mono',monospace;font-size:8px;letter-spacing:1px;padding:4px 8px;cursor:pointer;text-transform:uppercase;}
.cal-seg button:last-child{border-right:none;}
.cal-seg button:hover{color:var(--o);}
.cal-seg button.on{background:rgba(255,102,0,.14);color:var(--a);}
#cal-refresh{background:none;border:1px solid var(--border);color:var(--dim);font-family:'Share Tech Mono',monospace;font-size:12px;line-height:1;padding:3px 8px;cursor:pointer;}
#cal-refresh:hover{color:var(--o);border-color:var(--o);}
#cal-refresh.spin{animation:ifspin .8s linear infinite;color:var(--o);}
#cal-meta{margin-left:auto;font-size:7px;color:var(--dim);letter-spacing:1px;text-align:right;}
#cal-meta .stale{color:var(--r);}
#cal-body{overflow-y:auto;padding:0 0 16px;position:relative;z-index:2;scrollbar-width:thin;scrollbar-color:var(--od) transparent;}
.cal-day{font-size:8px;letter-spacing:2px;color:var(--a);text-transform:uppercase;padding:9px 14px 5px;
  border-bottom:1px solid rgba(255,102,0,.14);background:var(--panel);position:sticky;top:0;z-index:3;}
.cal-day.today{color:var(--g);}
.cal-day.today:after{content:' \2190 TODAY';color:var(--g);font-size:7px;}
.cal-day .cnt{color:var(--dim);margin-left:5px;}
.cal-row{display:grid;grid-template-columns:52px 26px 30px 1fr;gap:8px;align-items:baseline;
  padding:6px 14px;border-bottom:1px solid rgba(255,102,0,.05);}
.cal-row.past{opacity:.62;}
.cal-time{font-size:9px;color:var(--dim);font-variant-numeric:tabular-nums;}
.cal-cc{font-size:8px;color:var(--o);border:1px solid var(--border);text-align:center;padding:1px 0;letter-spacing:.5px;}
.cal-dots{font-size:8px;letter-spacing:1px;}
.cal-i3{color:var(--r);}.cal-i2{color:var(--a);}.cal-i1{color:var(--dim);}.cal-i0{color:#2a1505;}
.cal-main{min-width:0;}
.cal-evt{font-size:10px;color:var(--txt);line-height:1.3;}
.cal-ref{font-size:7px;color:var(--dim);letter-spacing:.5px;margin-left:3px;}
.cal-vals{display:flex;gap:12px;margin-top:3px;font-size:7px;flex-wrap:wrap;}
.cal-vals span{color:var(--dim);letter-spacing:.5px;}
.cal-vals b{font-weight:normal;color:var(--txt);}
.cal-vals .k{color:var(--dim);}
.cal-a{font-size:9px;}
.cal-loading{display:flex;align-items:center;gap:10px;padding:30px 14px;font-size:8px;color:var(--dim);letter-spacing:2px;}
.cal-spin{width:14px;height:14px;border:1px solid rgba(255,102,0,.2);border-top-color:var(--o);border-radius:50%;animation:ifspin .8s linear infinite;}
.cal-empty{font-size:8px;color:var(--dim);letter-spacing:1px;padding:26px 14px;text-align:center;}
.cal-err{font-size:8px;color:var(--r);letter-spacing:1px;padding:22px 14px;text-align:center;line-height:1.8;}
</style>
<script>
(function(){
  'use strict';
  var IMPACT='all', RANGE='all', _cache=null, _tick=null;

  function esc(s){var d=document.createElement('div');d.textContent=(s==null?'':s);return d.innerHTML;}
  function sfx(n){try{if(window.NERV_SFX)window.NERV_SFX.play(n);}catch(e){}}
  function tzAbbr(){try{var s=new Date().toLocaleTimeString('en-US',{timeZoneName:'short'});var m=s.match(/[A-Z]{2,5}$|GMT[+-]\d+$/);return m?m[0]:'';}catch(e){return '';}}
  function num(v){if(v==null)return null;var n=parseFloat((''+v).replace(/[, ]/g,'').replace(/[^0-9.\-]/g,''));return isNaN(n)?null:n;}
  function surprise(a,c){var x=num(a),y=num(c);if(x==null||y==null)return 'flat';return x>y?'pos':(x<y?'neg':'flat');}

  function dayInfo(dateStr){
    var d=new Date((dateStr||'').replace(/^\w+\s+/,''));
    if(isNaN(d.getTime()))return {cls:'',rank:9e9};
    var t=new Date();var td=new Date(t.getFullYear(),t.getMonth(),t.getDate());
    var dd=new Date(d.getFullYear(),d.getMonth(),d.getDate());
    var cls=dd.getTime()===td.getTime()?'today':(dd<td?'past':'future');
    return {cls:cls,rank:dd.getTime()};
  }

  var launch=document.createElement('button');
  launch.id='cal-launch';launch.innerHTML='<span class="dot">\u25cf</span> &nbsp;CALENDAR';
  var overlay=document.createElement('div');overlay.id='cal-overlay';
  var modal=document.createElement('div');modal.id='cal-modal';
  modal.innerHTML=
    '<div class="scan"></div>'+
    '<div id="cal-hdr"><h2>ECONOMIC CALENDAR</h2><span id="cal-clock"></span><span id="cal-close">\u2715 CLOSE</span></div>'+
    '<div id="cal-ctrl">'+
      '<div class="cal-seg" id="cal-range">'+
        '<button data-r="all" class="on">ALL</button>'+
        '<button data-r="today">TODAY</button>'+
        '<button data-r="upcoming">UPCOMING</button>'+
      '</div>'+
      '<div class="cal-seg" id="cal-impact">'+
        '<button data-i="all" class="on">ALL</button>'+
        '<button data-i="med">MED+</button>'+
        '<button data-i="high">HIGH</button>'+
      '</div>'+
      '<button id="cal-refresh" title="Force fresh scrape">\u21bb</button>'+
      '<span id="cal-meta"></span>'+
    '</div>'+
    '<div id="cal-body"></div>';
  (function(){var bar=document.getElementById('nerv-launchbar');if(!bar){bar=document.createElement('div');bar.id='nerv-launchbar';document.body.appendChild(bar);}bar.appendChild(launch);})();
  document.body.appendChild(overlay);document.body.appendChild(modal);

  var body=modal.querySelector('#cal-body');
  var meta=modal.querySelector('#cal-meta');

  function tickClock(){var d=new Date();var t=('0'+d.getHours()).slice(-2)+':'+('0'+d.getMinutes()).slice(-2)+':'+('0'+d.getSeconds()).slice(-2);
    var c=document.getElementById('cal-clock');if(c)c.innerHTML=t+' <span class="tz">'+esc(tzAbbr())+'</span>';}
  function startTick(){if(_tick)return;tickClock();_tick=setInterval(tickClock,1000);}
  function stopTick(){if(_tick){clearInterval(_tick);_tick=null;}}

  function open(){overlay.style.display='block';modal.style.display='flex';sfx('intel');startTick();load();}
  function close(){overlay.style.display='none';modal.style.display='none';sfx('deselect');stopTick();}
  launch.addEventListener('click',open);
  overlay.addEventListener('click',close);
  modal.querySelector('#cal-close').addEventListener('click',close);
  document.addEventListener('keydown',function(e){if(e.key==='Escape'&&modal.style.display==='flex')close();});

  modal.querySelector('#cal-range').addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;
    RANGE=b.dataset.r;this.querySelectorAll('button').forEach(function(x){x.classList.toggle('on',x===b);});render(_cache);});
  modal.querySelector('#cal-impact').addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;
    IMPACT=b.dataset.i;this.querySelectorAll('button').forEach(function(x){x.classList.toggle('on',x===b);});render(_cache);});
  modal.querySelector('#cal-refresh').addEventListener('click',function(){this.classList.add('spin');load(true);});

  function load(force){
    body.innerHTML='<div class="cal-loading"><div class="cal-spin"></div><span>SCRAPING EVENT CALENDAR\u2026</span></div>';
    fetch('/api/calendar'+(force?'?force=1':''))
      .then(function(r){return r.json();})
      .then(function(data){_cache=data;render(data);})
      .catch(function(e){body.innerHTML='<div class="cal-err">\u26a0 FEED UNREACHABLE<br>'+esc(e.message)+'</div>';})
      .then(function(){var rb=document.getElementById('cal-refresh');if(rb)rb.classList.remove('spin');});
  }

  function dots(imp){
    imp=imp||0;var s='';for(var i=1;i<=3;i++)s+=(i<=imp?'\u25cf':'\u25cb');
    return '<span class="cal-dots cal-i'+imp+'">'+s+'</span>';
  }
  function passImpact(imp){if(IMPACT==='all')return true;if(IMPACT==='med')return (imp||0)>=2;return (imp||0)>=3;}

  function evtRow(ev,dcls){
    var vals=[];
    var aCls=surprise(ev.actual, ev.consensus||ev.forecast);
    if(ev.actual)    vals.push('<span class="k">A</span> <b class="cal-a '+aCls+'">'+esc(ev.actual)+'</b>');
    if(ev.consensus) vals.push('<span class="k">C</span> <b>'+esc(ev.consensus)+'</b>');
    if(ev.forecast)  vals.push('<span class="k">F</span> <b>'+esc(ev.forecast)+'</b>');
    if(ev.previous)  vals.push('<span class="k">P</span> <b>'+esc(ev.previous)+(ev.revised?' \u00ae':'')+'</b>');
    return '<div class="cal-row '+(dcls==='past'?'past':'')+'">'+
      '<div class="cal-time">'+esc(ev.time||'\u00b7\u00b7')+'</div>'+
      '<div class="cal-cc">'+esc(ev.country||'')+'</div>'+
      '<div>'+dots(ev.importance)+'</div>'+
      '<div class="cal-main"><div class="cal-evt">'+esc(ev.event)+(ev.ref?'<span class="cal-ref">'+esc(ev.ref)+'</span>':'')+'</div>'+
        (vals.length?'<div class="cal-vals">'+vals.join('')+'</div>':'')+
      '</div>'+
    '</div>';
  }

  function render(data){
    if(!data)return;
    var bits=[];
    if(data.fetched_at){var age=data.age_s==null?'?':(data.age_s<90?data.age_s+'s':Math.round(data.age_s/60)+'m');bits.push('UPDATED '+age+' AGO');}
    if(data.stale)bits.push('<span class="stale">STALE'+(data.error?' \u2014 '+esc((''+data.error).slice(0,32)):'')+'</span>');
    meta.innerHTML=bits.join(' &middot; ');

    var days=(data.days||[]).slice();
    if(!days.length){body.innerHTML='<div class="cal-empty">NO CALENDAR DATA</div>';return;}

    var html='', shown=0, todayEl=-1, pos=0;
    days.forEach(function(d){
      var info=dayInfo(d.date);
      if(RANGE==='today'&&info.cls!=='today')return;
      if(RANGE==='upcoming'&&info.cls==='past')return;
      var evs=(d.events||[]).filter(function(e){return passImpact(e.importance);});
      if(!evs.length)return;
      html+='<div class="cal-day '+info.cls+'" data-pos="'+pos+'">'+esc(d.date||'Scheduled')+'<span class="cnt">'+evs.length+'</span></div>';
      if(info.cls==='today')todayEl=pos;
      pos++;
      evs.forEach(function(e){html+=evtRow(e,info.cls);shown++;});
    });
    body.innerHTML=shown?html:'<div class="cal-empty">NO EVENTS MATCH FILTER</div>';

    // jump to today's section when showing the full range
    if(todayEl>=0&&RANGE==='all'){
      var el=body.querySelector('.cal-day[data-pos="'+todayEl+'"]');
      if(el)body.scrollTop=Math.max(0,el.offsetTop-4);
    }else body.scrollTop=0;
  }

  console.log('[CAL] Economic calendar panel loaded (TradingEconomics)');
})();
</script>"""



COMMODITIES_SCRIPT = r"""
<style>
#nerv-launchbar{position:fixed;top:12px;left:50%;transform:translateX(-50%);display:flex;gap:8px;z-index:9000;}
#com-launch{position:relative;z-index:9000;
  background:var(--panel);border:1px solid var(--border);color:var(--o);
  font-family:'Share Tech Mono',monospace;font-size:9px;letter-spacing:2px;
  padding:6px 14px;cursor:pointer;text-transform:uppercase;transition:all .12s;}
#com-launch:hover{border-color:var(--o);box-shadow:0 0 16px rgba(255,102,0,.12) inset;color:var(--a);}
#com-launch .dot{color:var(--g);animation:blink 2s step-end infinite;}
#com-overlay{position:fixed;inset:0;background:rgba(0,0,0,.78);z-index:9100;display:none;}
#com-modal{position:fixed;top:50%;left:50%;transform:translate(-50%,-50%);z-index:9200;
  display:none;width:min(760px,95vw);max-height:86vh;background:var(--panel);
  border:1px solid var(--border);box-shadow:0 0 40px rgba(255,102,0,.08);
  font-family:'Share Tech Mono',monospace;flex-direction:column;overflow:hidden;}
#com-modal .scan{position:absolute;inset:0;pointer-events:none;z-index:1;
  background:repeating-linear-gradient(0deg,rgba(255,60,0,.04) 0,rgba(255,60,0,.04) 1px,transparent 1px,transparent 4px);}
#com-hdr{display:flex;align-items:center;gap:10px;padding:12px 14px;border-bottom:1px solid var(--border);position:relative;z-index:2;}
#com-hdr h2{font-family:'Orbitron',sans-serif;font-size:12px;letter-spacing:3px;color:var(--o);margin:0;}
#com-clock{margin-left:auto;font-size:11px;color:var(--g);letter-spacing:1px;font-variant-numeric:tabular-nums;}
#com-clock .tz{color:var(--dim);font-size:7px;letter-spacing:1px;}
#com-close{font-size:9px;color:var(--dim);letter-spacing:1px;cursor:pointer;padding:2px 6px;border:1px solid transparent;}
#com-close:hover{color:var(--r);border-color:var(--r);}
#com-ctrl{display:flex;flex-wrap:wrap;align-items:center;gap:6px;padding:8px 14px;border-bottom:1px solid rgba(255,102,0,.12);position:relative;z-index:2;}
#com-cats{display:flex;flex-wrap:wrap;gap:4px;}
#com-cats button{background:none;border:1px solid var(--border);color:var(--dim);font-family:'Share Tech Mono',monospace;
  font-size:7px;letter-spacing:1px;padding:3px 7px;cursor:pointer;text-transform:uppercase;}
#com-cats button:hover{color:var(--o);}
#com-cats button.on{background:rgba(255,102,0,.14);color:var(--a);border-color:var(--border);}
.com-seg{display:flex;border:1px solid var(--border);}
.com-seg button{background:none;border:none;border-right:1px solid var(--border);color:var(--dim);
  font-family:'Share Tech Mono',monospace;font-size:8px;letter-spacing:1px;padding:4px 8px;cursor:pointer;text-transform:uppercase;}
.com-seg button:last-child{border-right:none;}
.com-seg button:hover{color:var(--o);}
.com-seg button.on{background:rgba(255,102,0,.14);color:var(--a);}
#com-refresh{background:none;border:1px solid var(--border);color:var(--dim);font-family:'Share Tech Mono',monospace;font-size:12px;line-height:1;padding:3px 8px;cursor:pointer;}
#com-refresh:hover{color:var(--o);border-color:var(--o);}
#com-refresh.spin{animation:ifspin .8s linear infinite;color:var(--o);}
#com-meta{margin-left:auto;font-size:7px;color:var(--dim);letter-spacing:1px;text-align:right;}
#com-meta .stale{color:var(--r);}
#com-body{overflow-y:auto;padding:4px 14px 16px;position:relative;z-index:2;scrollbar-width:thin;scrollbar-color:var(--od) transparent;}
.com-cat{font-size:8px;letter-spacing:2px;color:var(--a);text-transform:uppercase;padding:12px 0 5px;
  border-bottom:1px solid rgba(255,102,0,.12);margin-bottom:3px;position:sticky;top:0;background:var(--panel);z-index:3;}
.com-cat .cnt{color:var(--dim);font-size:7px;margin-left:4px;}
.com-row{padding:6px 0;border-bottom:1px solid rgba(255,102,0,.05);}
.com-top{display:flex;align-items:baseline;gap:10px;}
.com-name{flex:1;font-size:10px;color:var(--txt);line-height:1.3;}
.com-name b{font-weight:normal;color:var(--txt);}
.com-unit{font-size:7px;color:var(--dim);letter-spacing:.5px;}
.com-tag{font-size:6px;color:var(--o);border:1px solid var(--border);padding:0 3px;letter-spacing:1px;}
.com-price{font-size:11px;color:#fff;letter-spacing:.5px;font-variant-numeric:tabular-nums;min-width:74px;text-align:right;}
.com-chg{font-size:10px;font-variant-numeric:tabular-nums;min-width:62px;text-align:right;}
.com-tf{display:flex;gap:12px;margin-top:3px;flex-wrap:wrap;align-items:baseline;}
.com-tf span{font-size:7px;letter-spacing:.5px;color:var(--dim);}
.com-tf b{font-weight:normal;}
.com-date{margin-left:auto;color:var(--dim);opacity:.7;}
.pos{color:var(--g);}
.neg{color:var(--r);}
.flat{color:var(--dim);}
.com-loading{display:flex;align-items:center;gap:10px;padding:30px 0;font-size:8px;color:var(--dim);letter-spacing:2px;}
.com-spin{width:14px;height:14px;border:1px solid rgba(255,102,0,.2);border-top-color:var(--o);border-radius:50%;animation:ifspin .8s linear infinite;}
.com-empty{font-size:8px;color:var(--dim);letter-spacing:1px;padding:26px 0;text-align:center;}
.com-err{font-size:8px;color:var(--r);letter-spacing:1px;padding:22px 0;text-align:center;line-height:1.8;}
@media (max-width:560px){#com-launch{font-size:8px;padding:5px 10px;}.com-price{min-width:60px;}}
</style>
<script>
(function(){
  'use strict';
  var CAT='ALL', MODE='grouped', _cache=null, _tick=null;
  var SHORT={'Agricultural':'AGRI','Industrial':'IND','Livestock':'STOCK','Electricity':'ELEC','Index':'INDEX','Energy':'ENERGY','Metals':'METALS'};

  function esc(s){var d=document.createElement('div');d.textContent=(s==null?'':s);return d.innerHTML;}
  function sfx(n){try{if(window.NERV_SFX)window.NERV_SFX.play(n);}catch(e){}}
  function pnum(v){var n=parseFloat((''+(v||'')).replace(/[^0-9.\-]/g,''));return isNaN(n)?0:n;}
  function sign(v){if(v==null||v==='')return 'flat';var n=pnum(v);return n>0?'pos':(n<0?'neg':'flat');}
  function pct(v){if(!v)return '\u2014';var n=pnum(v);return (n>0?'+':'')+v;}
  function shortCat(c){return c==='ALL'?'ALL':(SHORT[c]||c.toUpperCase());}
  function tzAbbr(){try{var s=new Date().toLocaleTimeString('en-US',{timeZoneName:'short'});var m=s.match(/[A-Z]{2,5}$|GMT[+-]\d+$/);return m?m[0]:'';}catch(e){return '';}}

  var launch=document.createElement('button');
  launch.id='com-launch';launch.innerHTML='<span class="dot">\u25cf</span> &nbsp;COMMODITIES';
  var overlay=document.createElement('div');overlay.id='com-overlay';
  var modal=document.createElement('div');modal.id='com-modal';
  modal.innerHTML=
    '<div class="scan"></div>'+
    '<div id="com-hdr"><h2>COMMODITIES // LIVE QUOTES</h2><span id="com-clock"></span><span id="com-close">\u2715 CLOSE</span></div>'+
    '<div id="com-ctrl">'+
      '<div id="com-cats"></div>'+
      '<div class="com-seg" id="com-mode">'+
        '<button data-m="grouped" class="on">GROUPED</button>'+
        '<button data-m="gainers">GAINERS</button>'+
        '<button data-m="losers">LOSERS</button>'+
      '</div>'+
      '<button id="com-refresh" title="Force fresh scrape">\u21bb</button>'+
      '<span id="com-meta"></span>'+
    '</div>'+
    '<div id="com-body"></div>';
  (function(){var bar=document.getElementById('nerv-launchbar');if(!bar){bar=document.createElement('div');bar.id='nerv-launchbar';document.body.appendChild(bar);}bar.appendChild(launch);})();
  document.body.appendChild(overlay);document.body.appendChild(modal);

  var body=modal.querySelector('#com-body');
  var meta=modal.querySelector('#com-meta');
  var catbar=modal.querySelector('#com-cats');

  function tickClock(){var d=new Date();var t=('0'+d.getHours()).slice(-2)+':'+('0'+d.getMinutes()).slice(-2)+':'+('0'+d.getSeconds()).slice(-2);
    var c=document.getElementById('com-clock');if(c)c.innerHTML=t+' <span class="tz">'+esc(tzAbbr())+'</span>';}
  function startTick(){if(_tick)return;tickClock();_tick=setInterval(tickClock,1000);}
  function stopTick(){if(_tick){clearInterval(_tick);_tick=null;}}

  function open(){overlay.style.display='block';modal.style.display='flex';sfx('intel');startTick();load();}
  function close(){overlay.style.display='none';modal.style.display='none';sfx('deselect');stopTick();}
  launch.addEventListener('click',open);
  overlay.addEventListener('click',close);
  modal.querySelector('#com-close').addEventListener('click',close);
  document.addEventListener('keydown',function(e){if(e.key==='Escape'&&modal.style.display==='flex')close();});

  catbar.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;CAT=b.dataset.c;render(_cache);});
  modal.querySelector('#com-mode').addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;
    MODE=b.dataset.m;this.querySelectorAll('button').forEach(function(x){x.classList.toggle('on',x===b);});render(_cache);});
  modal.querySelector('#com-refresh').addEventListener('click',function(){this.classList.add('spin');load(true);});

  function load(force){
    body.innerHTML='<div class="com-loading"><div class="com-spin"></div><span>SCRAPING COMMODITIES BOARD\u2026</span></div>';
    fetch('/api/commodities'+(force?'?force=1':''))
      .then(function(r){return r.json();})
      .then(function(data){_cache=data;render(data);})
      .catch(function(e){body.innerHTML='<div class="com-err">\u26a0 FEED UNREACHABLE<br>'+esc(e.message)+'</div>';})
      .then(function(){var rb=document.getElementById('com-refresh');if(rb)rb.classList.remove('spin');});
  }

  function tf(label,v){return '<span>'+label+' <b class="'+sign(v)+'">'+(v?esc(v):'\u2014')+'</b></span>';}
  function rowHTML(it,showCat){
    return '<div class="com-row">'+
      '<div class="com-top">'+
        '<div class="com-name">'+(showCat?'<span class="com-tag">'+esc(shortCat(it._cat))+'</span> ':'')+
          '<b>'+esc(it.name)+'</b> <span class="com-unit">'+esc(it.unit)+'</span></div>'+
        '<div class="com-price">'+esc(it.price)+'</div>'+
        '<div class="com-chg '+sign(it.pct)+'">'+pct(it.pct)+'</div>'+
      '</div>'+
      '<div class="com-tf">'+tf('W',it.weekly)+tf('M',it.monthly)+tf('YTD',it.ytd)+tf('Y',it.yoy)+
        '<span class="com-date">'+esc(it.date)+'</span></div>'+
    '</div>';
  }

  function render(data){
    if(!data)return;
    var bits=[];
    if(data.fetched_at){var age=data.age_s==null?'?':(data.age_s<90?data.age_s+'s':Math.round(data.age_s/60)+'m');bits.push('UPDATED '+age+' AGO');}
    if(data.updated)bits.push('TE: '+esc(data.updated));
    if(data.stale)bits.push('<span class="stale">STALE'+(data.error?' \u2014 '+esc((''+data.error).slice(0,36)):'')+'</span>');
    meta.innerHTML=bits.join(' &middot; ');

    var groups=data.groups||[];
    var cats=['ALL'].concat(groups.map(function(g){return g.category;}));
    if(CAT!=='ALL'&&cats.indexOf(CAT)<0)CAT='ALL';
    catbar.innerHTML=cats.map(function(c){return '<button data-c="'+esc(c)+'"'+(c===CAT?' class="on"':'')+'>'+esc(shortCat(c))+'</button>';}).join('');

    if(!groups.length){body.innerHTML='<div class="com-empty">NO COMMODITY DATA</div>';return;}

    var html='';
    if(MODE==='grouped'){
      groups.forEach(function(g){
        if(CAT!=='ALL'&&g.category!==CAT)return;
        html+='<div class="com-cat">'+esc(g.category)+'<span class="cnt">'+g.items.length+'</span></div>';
        g.items.forEach(function(it){html+=rowHTML(it,false);});
      });
    }else{
      var all=[];
      groups.forEach(function(g){if(CAT==='ALL'||g.category===CAT)g.items.forEach(function(it){var o={};for(var k in it)o[k]=it[k];o._cat=g.category;all.push(o);});});
      if(MODE==='gainers'){
        all=all.filter(function(it){return pnum(it.pct)>0;});
        all.sort(function(a,b){return pnum(b.pct)-pnum(a.pct);});
      }else{
        all=all.filter(function(it){return pnum(it.pct)<0;});
        all.sort(function(a,b){return pnum(a.pct)-pnum(b.pct);});
      }
      all.forEach(function(it){html+=rowHTML(it,true);});
    }
    body.innerHTML=html||'<div class="com-empty">NO MATCHES</div>';
    body.scrollTop=0;
  }

  console.log('[COM] Commodities panel loaded (TradingEconomics source)');
})();
</script>"""


@app.route("/")
def index():
    with open(GLOBE_HTML_PATH, "r", encoding="utf-8") as f:
        html = f.read()
    assert OLD_CPANEL_CSS in html, "cpanel CSS not found in globe.html"
    html = html.replace(OLD_CPANEL_CSS, NEW_CPANEL_CSS, 1)

    old_select = _extract_select_country(html)
    if old_select:
        html = html.replace(old_select, NEW_SELECT, 1)
    else:
        logging.warning("Could not find selectCountry in globe.html")
    html = html.replace("CASPER-3", "JUICE-3")

    # ── Fix partial-visibility country fill ──
    # Original skips fill for partially visible polygons causing large countries
    # to lose their shading near the globe edge. Since we clip to the globe circle,
    # we can safely fill using only visible points.
    OLD_PARTIAL = """    } else {
      // Partial: stroke each contiguous visible segment as its own independent path.
      // Never join segments — that connection line is what causes the spike/triangle.
      ctx.strokeStyle=strokeStyle;ctx.lineWidth=lineWidth;
      if(mode==='sel'){ctx.shadowColor='rgba(255,140,0,0.6)';ctx.shadowBlur=12*pulse;}
      let seg=[];
      for(const p of pts){
        if(p.vis){
          seg.push(p);
        } else {
          if(seg.length>=2){
            ctx.beginPath();
            ctx.moveTo(seg[0].sx,seg[0].sy);
            for(let i=1;i<seg.length;i++) ctx.lineTo(seg[i].sx,seg[i].sy);
            ctx.stroke();
          }
          seg=[];
        }
      }
      if(seg.length>=2){
        ctx.beginPath();
        ctx.moveTo(seg[0].sx,seg[0].sy);
        for(let i=1;i<seg.length;i++) ctx.lineTo(seg[i].sx,seg[i].sy);
        ctx.stroke();
      }
      ctx.shadowBlur=0;
      // No fill for partial rings — avoids implicit-close triangle artifact
    }"""
    NEW_PARTIAL = """    } else {
      // Partial visibility: fill using ALL projected points.
      // The globe clip circle (set above) masks anything behind the edge.
      if(mode==='sel'){ctx.fillStyle=rc.s;}
      else if(mode==='hov'){ctx.fillStyle=rc.h;}
      else{ctx.fillStyle=rc.f;}
      ctx.beginPath();
      ctx.moveTo(pts[0].sx,pts[0].sy);
      for(let i=1;i<pts.length;i++) ctx.lineTo(pts[i].sx,pts[i].sy);
      ctx.closePath();
      ctx.fill();
      // Stroke visible segments individually (no cross-globe lines)
      ctx.strokeStyle=strokeStyle;ctx.lineWidth=lineWidth;
      if(mode==='sel'){ctx.shadowColor='rgba(255,140,0,0.6)';ctx.shadowBlur=12*pulse;}
      let seg=[];
      for(const p of pts){
        if(p.vis){
          seg.push(p);
        } else {
          if(seg.length>=2){
            ctx.beginPath();
            ctx.moveTo(seg[0].sx,seg[0].sy);
            for(let i=1;i<seg.length;i++) ctx.lineTo(seg[i].sx,seg[i].sy);
            ctx.stroke();
          }
          seg=[];
        }
      }
      if(seg.length>=2){
        ctx.beginPath();
        ctx.moveTo(seg[0].sx,seg[0].sy);
        for(let i=1;i<seg.length;i++) ctx.lineTo(seg[i].sx,seg[i].sy);
        ctx.stroke();
      }
      ctx.shadowBlur=0;
    }"""
    html = html.replace(OLD_PARTIAL, NEW_PARTIAL, 1)
    html = html.replace(
        '<div id="magi-face-placeholder"><div class="cross">\u2295</div></div>',
        '<div id="magi-face-placeholder"><img src="/juice3.jpg" style="width:100%;height:100%;object-fit:cover;"></div>'
    )
    html = html.replace("AWAIT<br>IMAGE",
        '<img src="/juice3.jpg" style="width:100%;height:100%;object-fit:cover;">')
    html = html.replace("</body>", INTEL_SCRIPT + "\n" + MAGI_SCRIPT + "\n" + SFX_SCRIPT + "\n" + COMMODITIES_SCRIPT + "\n" + CURRENCIES_SCRIPT + "\n" + BONDS_SCRIPT + "\n" + CDS_SCRIPT + "\n" + CALENDAR_SCRIPT + "\n</body>", 1)
    return html

@app.route("/api/countries")
def api_countries():
    return jsonify({"countries": get_all_countries(), "regions": get_regions()})

@app.route("/api/headlines/<country>")
def api_headlines(country):
    max_h = request.args.get("max", 25, type=int)
    force = request.args.get("force", "0") == "1"

    if not force:
        cached = get_cached(country)
        if cached:
            return jsonify(cached)

    result = run_async(_get_crawler().crawl_country(country, max_headlines=max_h))
    if not result.get("error"):
        set_cached(country, result)
    return jsonify(result)


@app.route("/api/cache/stats")
def api_cache_stats():
    return jsonify(cache_stats())


@app.route("/api/cache/all")
def api_cache_all():
    """All fresh cached headlines in one payload — the bot's feed."""
    return jsonify(get_all_cached())


@app.route("/api/commodities")
def api_commodities():
    """TradingEconomics commodities board, cached (10-min TTL) with stale fallback."""
    force = request.args.get("force", "0") == "1"
    return jsonify(commodities_feed.get_commodities(force=force))


@app.route("/api/currencies")
def api_currencies():
    """TradingEconomics USD currency board, cached (5-min TTL) with stale fallback."""
    force = request.args.get("force", "0") == "1"
    return jsonify(currencies_feed.get_currencies(force=force))


@app.route("/api/bonds")
def api_bonds():
    """TradingEconomics government bond yields, cached (10-min TTL) with stale fallback."""
    force = request.args.get("force", "0") == "1"
    return jsonify(bonds_feed.get_bonds(force=force))


@app.route("/api/cds")
def api_cds():
    """Sovereign CDS board (World Government Bonds), cached (30-min TTL) with stale fallback."""
    force = request.args.get("force", "0") == "1"
    return jsonify(cds_feed.get_cds(force=force))


@app.route("/api/calendar")
def api_calendar():
    """TradingEconomics economic calendar, cached (15-min TTL) with stale fallback."""
    force = request.args.get("force", "0") == "1"
    return jsonify(calendar_feed.get_calendar(force=force))


@app.route("/api/headlines-multi", methods=["POST"])
def api_headlines_multi():
    data = request.get_json()
    results = run_async(_get_crawler().crawl_multiple(
        data.get("countries", []), max_headlines=data.get("max", 15)
    ))
    return jsonify({"results": results})


# ── MAGI analysis bridge ─────────────────────────────────────────────────────

@app.after_request
def add_cors_for_magi(response):
    if request.path.startswith('/api/magi/'):
        response.headers['Access-Control-Allow-Origin'] = '*'
        response.headers['Access-Control-Allow-Headers'] = 'Content-Type'
        response.headers['Access-Control-Allow-Methods'] = 'GET, POST, OPTIONS'
    return response

@app.route("/api/magi/analyze", methods=["POST", "OPTIONS"])
def api_magi_analyze():
    if request.method == "OPTIONS":
        return "", 204
    global _magi_pending
    data = request.get_json() or {}
    country = data.get("country", "GLOBAL")
    logging.info("[MAGI] Analysis requested for: %s", country)
    with _magi_lock:
        if _magi_pending is not None:
            return jsonify({"status": "error", "error": "Analysis already in progress"}), 409
        evt = threading.Event()
        _magi_pending = {"country": country, "event": evt, "result": None, "error": None}
    finished = evt.wait(timeout=120)
    with _magi_lock:
        pending = _magi_pending
        _magi_pending = None
    if not finished:
        return jsonify({"status": "error", "error": "Timed out (120s) — is the SillyTavern chat tab open?"}), 504
    if pending.get("error"):
        return jsonify({"status": "error", "error": pending["error"]}), 502
    logging.info("[MAGI] Done for %s — %d chars", country, len(pending.get("result", "")))
    return jsonify({"status": "ok", "country": country, "response": pending["result"]})

@app.route("/api/magi/pending")
def api_magi_pending():
    with _magi_lock:
        if _magi_pending and _magi_pending["result"] is None and _magi_pending["error"] is None:
            return jsonify({"pending": True, "country": _magi_pending["country"]})
    return jsonify({"pending": False})

@app.route("/api/magi/complete", methods=["POST", "OPTIONS"])
def api_magi_complete():
    if request.method == "OPTIONS":
        return "", 204
    global _magi_pending
    data = request.get_json() or {}
    with _magi_lock:
        if _magi_pending is None:
            return jsonify({"status": "ignored"})
        if data.get("error"):
            _magi_pending["error"] = data["error"]
        else:
            _magi_pending["result"] = data.get("response", "(empty)")
        _magi_pending["event"].set()
    logging.info("[MAGI] Response delivered by inject.js")
    return jsonify({"status": "ok"})

@app.route("/magi-bridge.js")
def magi_bridge_js():
    js = r"""(function(){
  'use strict';
  var _busy=false;
  function esc(s){var d=document.createElement('div');d.textContent=s||'';return d.innerHTML;}
  function run(){
    if(_busy)return;
    var output=document.getElementById('magi-output');
    var btn=document.getElementById('magi-run');
    var tgt=document.getElementById('magi-target-name');
    if(!output||!btn)return;
    var country=(tgt?tgt.textContent.trim():'');
    if(country.indexOf('// ')===0)country=country.substring(3);
    country=country.trim();
    if(!country)country='GLOBAL';
    _busy=true;
    btn.disabled=true;btn.textContent='\u25c8  ANALYZING\u2026';
    output.innerHTML='<div style="display:flex;align-items:center;gap:10px;padding:12px 0;font-size:8px;color:var(--dim);letter-spacing:2px;"><div style="width:16px;height:16px;border:1px solid rgba(255,102,0,.2);border-top-color:var(--o);border-radius:50%;animation:ifspin .8s linear infinite;flex-shrink:0;"></div><span>JUICE-3 PROCESSING '+esc(country)+'\u2026</span></div>';
    fetch('/api/magi/analyze',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({country:country})})
    .then(function(r){return r.json();})
    .then(function(data){
      if(data.error){output.innerHTML='<span style="color:var(--r);font-size:8px;letter-spacing:1px;line-height:2;">\u26a0 '+esc(data.error)+'</span>';return;}
      var text=data.response||'(no response)';
      var html='<div style="white-space:pre-wrap;word-wrap:break-word;font-size:8px;color:var(--txt);line-height:1.9;letter-spacing:0.3px;">'+esc(text).split('\n').join('<br>')+'</div>';
      html+='<div style="font-size:6px;color:var(--dim);letter-spacing:1px;margin-top:8px;padding-top:6px;border-top:1px solid rgba(255,102,0,.1);">COMPLETED '+new Date().toLocaleTimeString().toUpperCase()+' | TARGET: '+esc(country)+'</div>';
      output.innerHTML=html;
    })
    .catch(function(e){output.innerHTML='<span style="color:var(--r);font-size:8px;letter-spacing:1px;line-height:2;">\u26a0 '+esc(e.message)+'</span>';})
    .finally(function(){_busy=false;if(btn){btn.disabled=false;btn.textContent='\u25b6   INITIATE ANALYSIS';}});
  }
  document.addEventListener('click',function(e){if(e.target&&e.target.id==='magi-run'){e.preventDefault();run();}});
  console.log('[MAGI] Bridge loaded');
})();"""
    return Response(js, mimetype='application/javascript')


if __name__ == "__main__":
    _start_warmer()
    print("\n" + "="*58)
    print("  NERV // GLOBAL INTELLIGENCE TERMINAL")
    print("  Open  http://localhost:5000")
    print("  Cache: headlines.db  |  TTL: 30 min")
    print("  MAGI: JUICE-3 analysis bridge active")
    print("="*58 + "\n")
    app.run(host="0.0.0.0", port=5000, debug=False)
