import json
from pathlib import Path
import re
import requests

raw = Path("commutepulse/data/raw")
HEADERS = {"User-Agent": "CommutePulse-Hackathon-Collector/1.0"}

out = {}
# Check chunk_13 & chunk_12 exact API paths around getphpdtreport & getHourlyData
for cid in ["12", "13"]:
    txt = (raw / "cmrl" / f"chunk_{cid}.js").read_text(encoding="utf-8", errors="ignore")
    out[f"chunk_{cid}_api_calls"] = re.findall(r'[a-zA-Z0-9_./:-]*api/[a-zA-Z0-9_./:-]+', txt)[:30]
    for kw in ["getphpdtreport", "getHourlyData", "getStationData"]:
        i = txt.find(kw)
        if i != -1:
            out[f"snippet_{kw}"] = txt[max(0, i-40):i+260]

# Check /api/token on commuters-dataapi
for method, path in [("GET", "/api/token"), ("POST", "/api/token")]:
    try:
        r = requests.request(method, f"https://commuters-dataapi.chennaimetrorail.org{path}", headers=HEADERS, timeout=8)
        out[f"token_{method}"] = {"status": r.status_code, "body": r.text[:300]}
    except Exception as exc:
        out[f"token_{method}"] = {"error": str(exc)}

# Check mtc/db_data.json days & speeds
d = json.loads((raw / "mtc" / "db_data.json").read_text(encoding="utf-8"))
out["mtc_db_days"] = d.get("days")
out["mtc_db_speeds"] = d.get("speeds")
out["mtc_db_coverage"] = d.get("coverage")

(raw / "cmrl_probe_details.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
print("Wrote cmrl_probe_details.json", flush=True)
