"""Etapa 7: métricas que alimentan la siguiente ideación."""
import json, requests
from pathlib import Path
from .common import ROOT, env, load
from .publish import graph, youtube_client, check_response

FILE = Path("data/metricas.json")

def views(target, video_id):
    if target == "youtube":
        items = youtube_client().videos().list(part="statistics", id=video_id).execute()["items"]
        return int(items[0]["statistics"].get("viewCount", 0)) if items else 0
    token = env(f"FB_PAGE_{target.split(':')[1].upper()}_TOKEN")
    data = check_response(requests.get(f"{graph()}/{video_id}/video_insights",
        params={"access_token": token}, timeout=60))["data"]
    found = [m["values"][0]["value"] for m in data
             if ("play" in m["name"] or "views" in m["name"]) and "time" not in m["name"]]
    return max((v for v in found if isinstance(v, int)), default=0)

def collect():
    rows = []
    for f in ROOT.glob("*/proyecto.json"):
        p = load(f.parent.name)
        for target, vid in p.get("publicado", {}).items():
            rows.append({"nicho": p["nicho"], "titulo": p["guion"]["titulo"],
                         "destino": target, "vistas": views(target, vid)})
    FILE.parent.mkdir(exist_ok=True)
    FILE.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    return sorted(rows, key=lambda r: -r["vistas"])

def history(nicho):
    if not FILE.exists(): return []
    rows = sorted((r for r in json.loads(FILE.read_text(encoding="utf-8")) if r["nicho"] == nicho),
                  key=lambda r: -r["vistas"])
    return rows if len(rows) <= 10 else rows[:5] + rows[-5:]
