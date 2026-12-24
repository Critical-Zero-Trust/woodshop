"""GSA CALC+ ceiling-rate snapshot. Reading is offline; only refresh() touches the network (api.gsa.gov, no key,
no personal data in the request: just the labor category title)."""
import datetime as dt
import json
import os
import urllib.parse
import urllib.request

URL = "https://api.gsa.gov/acquisition/calc/v3/api/ceilingrates/"


def snapshot_path(base):
    return os.path.join(base, "rates", "gsa-calc-snapshot.json")


def load(base):
    p = snapshot_path(base)
    if not os.path.exists(p):
        return None
    with open(p) as f:
        return json.load(f)


def query_title(title, opener=urllib.request.urlopen):
    q = "labor_category:" + title
    url = URL + "?" + urllib.parse.urlencode({"search": q, "page_size": 1})
    req = urllib.request.Request(url, headers={"User-Agent": "usage-report-rates/1"})
    with opener(req, timeout=60) as r:
        d = json.load(r)
    v = d["aggregations"]["histogram_percentiles"]["values"]
    return {"title": title, "query": q, "count": d["aggregations"]["wage_stats"]["count"],
            "p25": v["25.0"], "p50": v["50.0"], "p75": v["75.0"]}


def refresh(base, cfg, opener=urllib.request.urlopen, today=None):
    today = today or dt.date.today().isoformat()
    rates = {}
    for key, spec in cfg["labor"].items():
        r = query_title(spec["title"], opener)
        r["fetched"] = today
        rates[key] = r
    snap = {"source": URL, "fetched": today,
            "note": "GSA CALC+ fully burdened contract ceiling rates, USD per hour (percentiles of ceiling rates). Not salaries.",
            "rates": rates}
    p = snapshot_path(base)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f:
        json.dump(snap, f, indent=2)
        f.write("\n")
    return snap
