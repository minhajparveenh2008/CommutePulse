import json
from pathlib import Path
import re
import requests

raw = Path("commutepulse/data/raw")
HEADERS = {"User-Agent": "CommutePulse-Hackathon-Collector/1.0"}


def main():
    out = {}

    d = json.loads((raw / "mtc" / "db_data.json").read_text(encoding="utf-8"))
    out["mtc_db_data_keys"] = {
        k: (len(v) if isinstance(v, (list, dict)) else v) for k, v in d.items()
    }
    # Grab official.json & reports.json too
    for rel in ["official.json", "reports.json"]:
        r = requests.get(f"https://mtc.reclaimchennai.city/db/{rel}", headers=HEADERS, timeout=10)
        if r.ok:
            (raw / "mtc" / f"db_{rel}").write_bytes(r.content)
            out[f"mtc_{rel}"] = r.json()

    ri = json.loads((raw / "mtc" / "db_route_index.json").read_text(encoding="utf-8"))
    out["mtc_route_index_sample"] = ri[:3] if isinstance(ri, list) else list(ri.items())[:3]

    bi = json.loads((raw / "mtc" / "db_bus_index.json").read_text(encoding="utf-8"))
    out["mtc_bus_index_len"] = len(bi)
    out["mtc_bus_index_sample"] = bi[:3] if isinstance(bi, list) else list(bi.items())[:3]

    # Inspect CMRL Angular runtime & chunk 13 (PhpdtdashboardModule) & 12 (PassengerflowModule)
    rt_html = (raw / "cmrl" / "phpdt.html").read_text(encoding="utf-8", errors="ignore")
    runtime_js_name = re.search(r"runtime-es2015\.[a-f0-9]+\.js", rt_html)
    if runtime_js_name:
        r_js = requests.get(f"https://commuters-data.chennaimetrorail.org/{runtime_js_name.group(0)}", headers=HEADERS, timeout=10).text
        hashes = re.findall(r'(\d+):"([a-f0-9]+)"', r_js)
        out["cmrl_runtime_chunks"] = hashes
        for cid, chash in hashes:
            if cid in ("12", "13"):
                chunk_url = f"https://commuters-data.chennaimetrorail.org/{cid}-es2015.{chash}.js"
                cr = requests.get(chunk_url, headers=HEADERS, timeout=10)
                if cr.ok:
                    (raw / "cmrl" / f"chunk_{cid}.js").write_bytes(cr.content)
                    endpoints = sorted(set(re.findall(r'["\'](/api/[^"\']+|https?://[^"\']+)["\']', cr.text)))
                    out[f"cmrl_chunk_{cid}_endpoints"] = endpoints

    # Probe CMRL commuters-dataapi endpoints if found
    cmrl_probes = {}
    for ep in out.get("cmrl_chunk_13_endpoints", []) + out.get("cmrl_chunk_12_endpoints", []):
        if ep.startswith("/api/"):
            full_url = f"https://commuters-dataapi.chennaimetrorail.org{ep}"
            try:
                pr = requests.get(full_url, headers=HEADERS, timeout=8)
                cmrl_probes[ep] = {"status": pr.status_code, "bytes": len(pr.content), "preview": pr.text[:300]}
            except Exception as exc:
                cmrl_probes[ep] = {"error": str(exc)}
    out["cmrl_api_probes"] = cmrl_probes

    (raw / "cmrl_mtc_inspection.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print("Saved cmrl_mtc_inspection.json", flush=True)


if __name__ == "__main__":
    main()
