#!/usr/bin/env python3
"""Server-side public-data collector for MILCHO HUB. No credentials are stored here."""
import json, math, re, time, os, shutil, subprocess, tempfile, html
from datetime import datetime, timezone
from urllib.request import Request, urlopen
from html.parser import HTMLParser

BASE = "https://raw.githubusercontent.com/yyoncho/eso-dashboard/data/data/"
URLS = {
    "generation": "https://www.eso.bg/api/rabota_na_EEC_json.php",
    "flows": "https://www.eso.bg/api/scada_live_json_pure.php",
    "frequency": "https://www.eso.bg/api/freq.json.php",
    "load": BASE + "today.jsonl",
    "official_load": "https://www.eso.bg/api/last24load.json.php",
    "ibex": "https://api.energy-charts.info/price?bzn=BG",
    "npp": "https://www.kznpp.org/bg/proizvodstvo/danni-za-elektroproizvodstvoto",
}
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; MILCHO-HUB/1.0)",
    "Accept": "application/json,text/plain,text/html,*/*",
    "Cache-Control": "no-cache",
    "Pragma": "no-cache",
    "Referer": "https://www.eso.bg/doc/?460",
}
def get(url, timeout=18):
    req=Request(url + ("&" if "?" in url else "?") + "_hub=" + str(int(time.time()*1000)), headers=HEADERS)
    with urlopen(req, timeout=timeout) as response:
        return response.read().decode("utf-8", "replace")
def number(v):
    try:
        x=float(str(v).replace(" ", "").replace(",", "."))
        return x if math.isfinite(x) else None
    except Exception:
        return None
def flatten(obj, out=None):
    out={} if out is None else out
    if isinstance(obj, dict):
        for k,v in obj.items():
            if isinstance(v,(dict,list)): flatten(v,out)
            else: out[str(k)]=v
    elif isinstance(obj,list):
        for item in obj:
            if isinstance(item,(list,tuple)) and len(item)>=2 and isinstance(item[0],str):
                out[item[0]]=item[1]
                flatten(item,out)
            elif isinstance(item,(dict,list)): flatten(item,out)
    return out
def pick(flat,*names):
    norm=lambda x: re.sub(r"\s+"," ",re.sub(r"\s*[0-9]+(?:[.,][0-9]+)?%","",str(x).strip().lower())).strip(" :;-—")
    wanted=[norm(n) for n in names]
    for exact in (True,False):
        for k,v in flat.items():
            nk=norm(k)
            if (nk in wanted) if exact else any(nk.startswith(w) for w in wanted if w):
                x=number(v)
                if x is not None: return x
    return None
def find_frequency(obj):
    if isinstance(obj,dict):
        for k,v in obj.items():
            if any(t in str(k).lower() for t in ("freq","hz","чест")):
                x=number(v)
                if x is not None and 45<=x<=55: return x
            x=find_frequency(v)
            if x is not None: return x
    elif isinstance(obj,list):
        for v in obj:
            x=find_frequency(v)
            if x is not None:return x
    elif isinstance(obj,(int,float)) and 45<=float(obj)<=55:return float(obj)
    return None
def fresh_mirror():
    mirror=json.loads(get(BASE+"latest.json",18))
    stamp=mirror.get("timestamp_utc")
    if not stamp:
        raise RuntimeError("ESO mirror timestamp missing")
    from datetime import datetime
    dt=datetime.fromisoformat(stamp.replace("Z","+00:00"))
    if (datetime.now(timezone.utc)-dt).total_seconds()>20*60:
        raise RuntimeError("ESO mirror snapshot is older than 20 minutes")
    return mirror

def browser_generation():
    """Render the official ESO operational page with a fresh Chromium profile."""
    chrome = next((p for p in (shutil.which("chromium"), shutil.which("chromium-browser"),
                               shutil.which("google-chrome"), shutil.which("google-chrome-stable"))
                   if p), None)
    if not chrome:
        raise RuntimeError("Chromium unavailable on collector runner")
    with tempfile.TemporaryDirectory(prefix="eso_hub_") as profile:
        url = "https://www.eso.bg/doc/?460&_scada_refresh=" + str(time.time_ns())
        cmd = [chrome, "--headless=new", "--no-sandbox", "--disable-gpu",
               "--disable-dev-shm-usage", "--disable-cache", "--incognito",
               "--no-first-run", "--disable-background-networking",
               "--disable-extensions", "--user-data-dir=" + profile,
               "--virtual-time-budget=4500", "--dump-dom", url]
        cp = subprocess.run(cmd, capture_output=True, text=True, timeout=25)
        if not cp.stdout:
            raise RuntimeError("ESO browser render failed: " + cp.stderr[-200:])
    page = re.sub(r"<script\b.*?</script>|<style\b.*?</style>", " ", cp.stdout, flags=re.I | re.S)
    page = html.unescape(re.sub(r"<[^>]+>", " ", page))
    page = re.sub(r"\s+", " ", page)
    out = {}
    labels = ["АЕЦ", "Кондензационни ТЕЦ", "Топлофикационни ТЕЦ",
              "Заводски ТЕЦ", "ВЕЦ", "Малки ВЕЦ", "ВяЕЦ", "ФЕЦ", "Био ЕЦ",
              "ССЕЕ - зареждане", "ССЕЕ - разреждане",
              "ССЕБ - зареждане", "ССЕБ - разреждане", "Помпи", "Товар на РБ"]
    for label in labels:
        pat = re.escape(label) + r"\s+(?:[0-9]{1,3}(?:[.,][0-9]+)?\s*%\s+)?([0-9][0-9\s.,]*)\s*(?:MW|МВт)\b"
        m = re.search(pat, page, re.I)
        if m:
            value = number(m.group(1))
            if value is not None:
                out[label] = value
    if not any(k in out for k in ("АЕЦ", "ФЕЦ", "ВЕЦ")):
        raise RuntimeError("Rendered ESO page contains no valid generation measurements")
    return out

def browser_dump(url, wait_ms=1800):
    """Render an ESO endpoint in a clean headless Chromium session."""
    chrome = next((p for p in (shutil.which("chromium"), shutil.which("chromium-browser"),
                               shutil.which("google-chrome"), shutil.which("google-chrome-stable"))
                   if p), None)
    if not chrome:
        raise RuntimeError("Chromium unavailable on collector runner")
    fresh_url = url + ("&" if "?" in url else "?") + "_hub_browser=" + str(time.time_ns())
    with tempfile.TemporaryDirectory(prefix="eso_hub_") as profile:
        cmd = [chrome, "--headless=new", "--no-sandbox", "--disable-gpu",
               "--disable-dev-shm-usage", "--disable-cache", "--disk-cache-size=1",
               "--incognito", "--no-first-run", "--disable-background-networking",
               "--disable-extensions", "--user-data-dir=" + profile,
               "--virtual-time-budget=" + str(wait_ms), "--dump-dom", fresh_url]
        cp = subprocess.run(cmd, capture_output=True, text=True, timeout=max(20, wait_ms // 1000 + 15))
        if not cp.stdout:
            raise RuntimeError("ESO browser render failed: " + cp.stderr[-300:])
        return cp.stdout

def official_current_load():
    """Extract the latest valid system load from the official ESO endpoint."""
    raw = json.loads(get(URLS["official_load"]))
    f = flatten(raw)
    value = pick(f, "load_mw", "Товар на РБ", "Товар")
    if value is None:
        found = []
        def walk(x):
            if isinstance(x, dict):
                for k, v in x.items():
                    if str(k).strip().lower() in ("load_mw", "товар на рб", "товар", "load"):
                        n = number(v)
                        if n is not None and n > 0: found.append(n)
                    if isinstance(v, (dict, list)): walk(v)
            elif isinstance(x, list):
                for item in x: walk(item)
        walk(raw)
        value = found[-1] if found else None
    if value is None or value <= 0:
        raise RuntimeError("Official ESO load endpoint returned no valid value")
    return value

def run():
    result={"updated_at":datetime.now(timezone.utc).isoformat(timespec="seconds"),"sources":{},"values":{},"series":[]}
    def source(name, fn):
        try:
            fn()
            result["sources"][name]={"ok":True}
        except Exception as e:
            result["sources"][name]={"ok":False,"error":str(e)[:240]}
    def generation():
        try:
            raw=browser_generation()
        except Exception:
            try:
                raw=json.loads(get(URLS["generation"]))
            except Exception:
                raw=fresh_mirror().get("raw_gen_api",[])
        f=flatten(raw); v=result["values"]
        keys=["АЕЦ","Кондензационни ТЕЦ","Топлофикационни ТЕЦ","Заводски ТЕЦ","ВЕЦ","Малки ВЕЦ","ВяЕЦ","ФЕЦ","Био ЕЦ"]
        for k in keys:
            x=pick(f,k)
            if x is not None:v[k]=x
        charge=pick(f,"ССЕБ - зареждане","ССЕЕ - зареждане")
        discharge=pick(f,"ССЕБ - разреждане","ССЕЕ - разреждане")
        pumps=pick(f,"Помпи")
        if charge is not None:v["batt_charge_mw"]=charge
        if discharge is not None:v["batt_discharge_mw"]=discharge
        if pumps is not None:v["pump_mw"]=pumps
        v["nuclear"]=v.get("АЕЦ")
        thermal_keys=["Кондензационни ТЕЦ","Топлофикационни ТЕЦ","Заводски ТЕЦ"]
        if any(k in v for k in thermal_keys):v["thermal"]=sum(v.get(k,0) for k in thermal_keys)
        hydro_keys=["ВЕЦ","Малки ВЕЦ"]
        if any(k in v for k in hydro_keys):v["hydro"]=sum(v.get(k,0) for k in hydro_keys)
        renewable_keys=["ВяЕЦ","ФЕЦ","Био ЕЦ"]
        if any(k in v for k in renewable_keys):v["renew"]=sum(v.get(k,0) for k in renewable_keys)
        if charge is not None or discharge is not None or pumps is not None:
            v["bess"]=(pumps or 0)+(charge or 0)-(discharge or 0)
        if not any(k in v for k in keys):
            mirror=fresh_mirror()
            for k in keys:
                x=number(mirror.get(k))
                if x is not None:v[k]=x
            for key in ("batt_charge_mw","batt_discharge_mw","pumps_mw","pump_mw","load_mw","Товар на РБ"):
                x=number(mirror.get(key))
                if x is not None:v[key]=x
            v["nuclear"]=v.get("АЕЦ")
            if any(k in v for k in ("Кондензационни ТЕЦ","Топлофикационни ТЕЦ","Заводски ТЕЦ")):v["thermal"]=sum(v.get(k,0) for k in ("Кондензационни ТЕЦ","Топлофикационни ТЕЦ","Заводски ТЕЦ"))
            if any(k in v for k in ("ВЕЦ","Малки ВЕЦ")):v["hydro"]=sum(v.get(k,0) for k in ("ВЕЦ","Малки ВЕЦ"))
            if any(k in v for k in ("ВяЕЦ","ФЕЦ","Био ЕЦ")):v["renew"]=sum(v.get(k,0) for k in ("ВяЕЦ","ФЕЦ","Био ЕЦ"))
            if any(k in v for k in ("batt_charge_mw","batt_discharge_mw","pump_mw","pumps_mw")):v["bess"]=(v.get("pump_mw",v.get("pumps_mw",0)) or 0)+(v.get("batt_charge_mw",0) or 0)-(v.get("batt_discharge_mw",0) or 0)
        if not any(k in v for k in keys):raise RuntimeError("ESO generation endpoint returned no recognized generation rows")
    def flows():
        v=result["values"]
        aliases={"SR_mw":("SR_mw","SR","Сърбия","Serbia"),
                 "RO_mw":("RO_mw","RO","Румъния","Romania"),
                 "TR_mw":("TR_mw","TR","Турция","Turkey"),
                 "MK_mw":("MK_mw","MK","Македония","Северна Македония","North Macedonia"),
                 "GR_mw":("GR_mw","GR","Гърция","Greece")}
        raw=None
        errors=[]
        # First choice: official live SCADA JSON with hard-refresh headers.
        try:
            raw=json.loads(get(URLS["flows"]))
        except Exception as exc:
            errors.append("direct ESO SCADA JSON: "+str(exc)[:160])
        # Second choice: ask Chromium to render the official endpoint, as in
        # the working desktop SCADA. This handles browser-dependent responses.
        if raw is None:
            try:
                dom=browser_dump(URLS["flows"], wait_ms=1800)
                page=re.sub(r"<script\b.*?</script>|<style\b.*?</style>", " ", dom, flags=re.I|re.S)
                page=html.unescape(re.sub(r"<[^>]+>", " ", page))
                match=re.search(r"(\{.*\}|\[.*\])", page, flags=re.S)
                if not match:
                    raise RuntimeError("Rendered ESO flow page contains no JSON")
                raw=json.loads(match.group(1))
            except Exception as exc:
                errors.append("Chromium ESO SCADA fallback: "+str(exc)[:160])
        if raw is not None:
            f=flatten(raw)
            for k,names in aliases.items():
                x=pick(f,*names)
                if x is not None:v[k]=x
            # Recover country/value objects when flattening loses the pair.
            country_names={"SR_mw":("сърбия","serbia","sr"),
                           "RO_mw":("румъния","romania","ro"),
                           "TR_mw":("турция","turkey","tr"),
                           "MK_mw":("македония","северна македония","north macedonia","mk"),
                           "GR_mw":("гърция","greece","gr")}
            def recover(obj):
                if isinstance(obj,dict):
                    keys={str(k).strip().lower():val for k,val in obj.items()}
                    label=next((keys[k].strip().lower() for k in
                                ("country","name","label","country_name","zone")
                                if isinstance(keys.get(k),str)),None)
                    if label:
                        for dest,names in country_names.items():
                            if label in names:
                                for key in ("value","flow","mw","power","exchange","value_mw"):
                                    x=number(keys.get(key))
                                    if x is not None:
                                        v[dest]=x
                                        break
                    for child in obj.values():recover(child)
                elif isinstance(obj,list):
                    for child in obj:recover(child)
            recover(raw)
        if not any(k in v for k in aliases):
            # Last-resort mirror fallback, never replace valid live values.
            try:
                mirror=fresh_mirror()
                for k in aliases:
                    x=number(mirror.get(k))
                    if x is not None:v[k]=x
                if "net_import_mw" in mirror and not any(k in v for k in aliases):
                    v["net"]=number(mirror["net_import_mw"])
            except Exception as exc:
                errors.append("validated mirror: "+str(exc)[:160])
        if not any(k in v for k in aliases) and "net" not in v:
            raise RuntimeError("ESO flow endpoint returned no country values; "+"; ".join(errors))
        if any(k in v for k in aliases):
            v["net"]=sum(v[k] for k in aliases if k in v)
    def load():
        rows=[json.loads(line) for line in get(URLS["load"],25).splitlines() if line.strip()]
        pts=[]
        for row in rows:
            t=row.get("timestamp_utc") or row.get("timestamp")
            x=number(row.get("load_mw",row.get("Товар на РБ")))
            if t and x is not None and x>0:pts.append({"t":t,"v":x})
        pts=pts[-288:]
        if len(pts)<2:raise RuntimeError("ESO load feed has fewer than two valid points")
        result["series"]=pts
        try:
            result["values"]["load"]=official_current_load()
        except Exception:
            result["values"]["load"]=pts[-1]["v"]
    def frequency():
        raw=json.loads(get(URLS["frequency"]))
        x=find_frequency(raw)
        if x is None:raise RuntimeError("Frequency value not found in ESO response")
        result["values"]["frequency"]=x
    def co2():
        # Trading Economics EU Carbon Permits daily CFD benchmark.
        page=get("https://tradingeconomics.com/commodity/carbon",25)
        txt=re.sub(r"<script\b.*?</script>|<style\b.*?</style>", " ", page, flags=re.I|re.S)
        txt=re.sub(r"<[^>]+>", " ", txt)
        txt=re.sub(r"&nbsp;|&#160;", " ", txt, flags=re.I)
        txt=re.sub(r"\s+", " ", txt)
        # Use the dated EU Carbon Permits sentence, never a generic commodity quote.
        m=re.search(
            r"EU Carbon Permits\s+(?:rose|fell|increased|decreased)\s+to\s+([0-9][0-9,.]*)\s+EUR\s+on\s+([A-Za-z]+\s+[0-9]{1,2},\s+[0-9]{4}),\s+(?:up|down)\s+([0-9,.]+)%",
            txt, re.I
        )
        if m:
            price=number(m.group(1))
            quote_date=m.group(2)
            change=number(m.group(3))
            if "down" in txt[m.start():m.end()].lower():
                change=-abs(change or 0)
        else:
            # Fallback to the page's explicit Actual / Daily Change block.
            m=re.search(r"EU Carbon Permits.{0,120}?Actual\s+([0-9][0-9,.]*)\s+Daily Change\s+([+-]?[0-9,.]+)%", txt, re.I)
            if not m:
                raise RuntimeError("Trading Economics EU Carbon Permits quote not found in fetched HTML")
            price=number(m.group(1))
            change=number(m.group(2))
            d=re.search(r"last updated on\s+([A-Za-z]+\s+[0-9]{1,2}\s+of\s+[0-9]{4})", txt, re.I)
            quote_date=d.group(1) if d else datetime.now(timezone.utc).strftime("%Y-%m-%d")
        if price is None or not 1 <= price <= 1000:
            raise RuntimeError("Trading Economics EUA price failed validation")
        result["values"]["co2_eur_t"]=price
        result["values"]["co2_daily_percent"]=change
        result["values"]["co2_quote_date"]=quote_date
    def ibex():
        # Do not relabel Energy-Charts BG prices as official IBEX data.
        # Public redistribution terms for the BG series are restrictive;
        # official IBEX API access requires a separate agreement/account.
        raise RuntimeError("Официален IBEX API достъп не е конфигуриран. Не публикуваме заместителна цена от Energy-Charts.")
    def npp():
        page=get(URLS["npp"])
        txt=re.sub(r"<script\\b.*?</script>|<style\\b.*?</style>"," ",page,flags=re.I|re.S)
        txt=re.sub(r"<[^>]+>"," ",txt);txt=re.sub(r"\\s+"," ",txt)
        for n in (5,6):
            m=re.search(r"Блок\\s*"+str(n)+r"\\s+([0-9][0-9\\s.,]*)\\s*MW",txt,re.I)
            if m:
                x=number(m.group(1))
                if x is not None:result["values"]["block"+str(n)]=x
        if "block5" not in result["values"] and "block6" not in result["values"]:
            raise RuntimeError("Unit 5/6 output not found in official page")

    class TPP2TableParser(HTMLParser):
        def __init__(self):
            super().__init__()
            self.rows=[];self.row=None;self.cell=None
        def handle_starttag(self,tag,attrs):
            tag=tag.lower()
            if tag=="tr":self.row=[]
            elif tag in ("td","th") and self.row is not None:self.cell=[]
        def handle_data(self,data):
            if self.cell is not None:self.cell.append(data)
        def handle_endtag(self,tag):
            tag=tag.lower()
            if tag in ("td","th") and self.cell is not None:
                self.row.append(" ".join(" ".join(self.cell).split()));self.cell=None
            elif tag=="tr" and self.row is not None:
                if self.row:self.rows.append(self.row)
                self.row=None

    def tpp2():
        """Collect the eight official Maritsa East 2 unit outputs; never infer missing values."""
        dom=browser_dump("https://www.tpp2.com/realtimedataouter.php?lang=bg",wait_ms=5500)
        parser=TPP2TableParser();parser.feed(dom)
        data={f"block{i}":None for i in range(1,9)}
        for row in parser.rows:
            joined=" ".join(row)
            for i in range(1,9):
                patterns=(rf"(?:енергоблок|блок|бл\.?|тг)\s*0?{i}(?!\d)",rf"\b0?{i}\s*(?:блок|енергоблок)\b")
                if any(re.search(pattern,joined,re.I) for pattern in patterns):
                    nums=[]
                    for cell in row:
                        for token in re.findall(r"(?<![\w])\d{1,4}(?:[.,]\d+)?",cell):
                            x=number(token)
                            if x is not None and 0<=x<=300:nums.append(x)
                    if nums:data[f"block{i}"]=nums[-1]
        if sum(x is not None for x in data.values())<8:
            candidates=sorted(parser.rows,key=lambda row:0 if "nel" in " ".join(row).lower() else 1)
            for row in candidates:
                label=" ".join(row).lower()
                if "mw" not in label and "мвт" not in label:continue
                nums=[]
                for cell in row:
                    for token in re.findall(r"(?<![\w])\d{1,4}(?:[.,]\d+)?",cell):
                        x=number(token)
                        if x is not None and 0<=x<=300:nums.append(x)
                if len(nums)>=8:
                    for i,x in enumerate(nums[-8:],1):data[f"block{i}"]=x
                    break
        page_text=re.sub(r"<script\b.*?</script>|<style\b.*?</style>"," ",dom,flags=re.I|re.S)
        page_text=html.unescape(re.sub(r"<[^>]+>"," ",page_text))
        page_text=re.sub(r"\s+"," ",page_text)
        for i in range(1,9):
            if data[f"block{i}"] is not None:continue
            patterns=(rf"(?:Енергоблок|Блок|Бл\.?|ТГ)\s*0?{i}\D{{0,90}}?([0-9][0-9\s.,]*)\s*(?:MW|МВт)",rf"(?:MW|МВт)\D{{0,40}}?(?:Енергоблок|Блок|Бл\.?|ТГ)\s*0?{i}\D{{0,30}}?([0-9][0-9\s.,]*)")
            for pattern in patterns:
                match=re.search(pattern,page_text,re.I)
                if match:
                    x=number(match.group(1))
                    if x is not None and 0<=x<=300:data[f"block{i}"]=x;break
        if not any(x is not None for x in data.values()):
            raise RuntimeError("Не са открити стойности за блоковете в страницата на ТЕЦ 2")
        data["complete"]=all(data[f"block{i}"] is not None for i in range(1,9))
        data["total_mw"]=sum(data[f"block{i}"] or 0 for i in range(1,9))
        data["received_at"]=datetime.now().astimezone().strftime("%H:%M:%S")
        data["source"]="TPP2 official live page"
        result["tpp2"]=data
    for name,fn in [("eso_generation",generation),("eso_flows",flows),("eso_load",load),("frequency",frequency),("ibex",ibex),("co2_eua",co2),("kozloduy",npp),("tpp2",tpp2)]:
        source(name,fn)
    # Retain last successful plant readings when an optional source is temporarily unavailable.
    if not result.get("tpp2") or "error" in result.get("tpp2", {}):
        try:
            with open("data.json", "r", encoding="utf-8") as previous_file:
                previous=json.load(previous_file)
            if not result.get("tpp2") and previous.get("tpp2"):
                result["tpp2"]=dict(previous["tpp2"])
                result["tpp2"]["error"]=result["sources"].get("tpp2",{}).get("error","TPP2 refresh failed")
        except Exception:
            pass
    if "block5" not in result["values"] or "block6" not in result["values"]:
        try:
            with open("data.json", "r", encoding="utf-8") as previous_file:
                previous=json.load(previous_file)
            for key in ("block5","block6"):
                if key not in result["values"] and key in previous.get("values",{}):
                    result["values"][key]=previous["values"][key]
        except Exception:
            pass
    result["sources"]["eso_generation"]["provider"]="ЕСО оперативна страница Chromium; резервен ЕСО API / валидирано огледало"
    result["sources"]["eso_flows"]["provider"]="ЕСО SCADA API; Chromium hard-refresh fallback; валидирано огледало"
    result["sources"]["eso_load"]["provider"]="ЕСО last24load за текущ товар (при достъпност); външно огледало за 24h серия и резервен товар"
    result["sources"]["frequency"]["provider"]="ЕСО frequency endpoint"
    result["sources"]["ibex"]["provider"]="БНЕБ/IBEX — няма конфигуриран официален API достъп"
    result["sources"]["co2_eua"]["provider"]="Trading Economics · EU Carbon Permits · дневна котировка CFD, EUR/tCO₂"
    result["sources"]["kozloduy"]["provider"]="Официален сайт на АЕЦ Козлодуй"
    result["sources"]["tpp2"]["provider"]="Официална страница за моментно производство на ТЕЦ Марица изток 2"
    # Engineering sanity gate: the browser table may expose both percentage and MW
    # columns. Never publish percentage figures as MW when the aggregate is implausibly
    # small relative to the independently measured system load.
    generation_keys = ("АЕЦ", "Кондензационни ТЕЦ", "Топлофикационни ТЕЦ",
                       "Заводски ТЕЦ", "ВЕЦ", "Малки ВЕЦ", "ВяЕЦ", "ФЕЦ", "Био ЕЦ")
    generation_total = sum(number(result["values"].get(k)) or 0 for k in generation_keys)
    system_load = number(result["values"].get("load"))
    if system_load is not None and system_load > 1000 and generation_total < system_load * 0.20:
        result["sources"]["eso_generation"] = {
            "ok": False,
            "provider": "ЕСО оперативна страница Chromium",
            "error": ("Отхвърлени стойности: сумата на производството е "
                      f"{generation_total:.1f} MW при товар {system_load:.1f} MW. "
                      "Вероятно е извлечена процентната колона вместо MW.")
        }
    # Publish a complete fresh snapshot only when every core ESO feed is valid.
    required_eso = ("eso_generation", "eso_flows", "eso_load", "frequency")
    failed = [name for name in required_eso if not result["sources"].get(name, {}).get("ok")]
    if failed:
        details = {name: result["sources"].get(name, {}) for name in failed}
        raise RuntimeError("Fresh ESO snapshot rejected; previous data.json preserved: " +
                           json.dumps(details, ensure_ascii=False))
    result["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with open("data.json","w",encoding="utf-8") as f:json.dump(result,f,ensure_ascii=False,indent=2)
    print(json.dumps(result["sources"],ensure_ascii=False))
if __name__=="__main__":run()

# Manual trigger: verify that the live data collector is still running.
# Commit-triggered validation: keep this collector path eligible for workflow checks.

# Scheduled refresh health-check marker. Trigger a fresh scheduled collector run after stale snapshot detection.
# Manual validation trigger: verify the scheduled ESO collector on main.

# 2026-11-26: retrigger scheduled live-data collector and verify fresh ESO snapshot.
