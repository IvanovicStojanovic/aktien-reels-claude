"""Lädt freie Fotos für die Look-Proben (nur im Arbeitszweig)."""
import json, os, sys
sys.path.insert(0, "engine")
import media
Z = {"kapitol": {"commons": "File:United States Capitol west front edit2.jpg"},
     "trump": {"wiki": "Donald Trump", "portrait": True}, "asml": {"commons": "File:ASML headquarters Veldhoven.jpg"},
     "binnenhof": {"wiki": "Binnenhof (Den Haag)", "query": "Binnenhof Den Haag"},
     "euflaggen": {"commons": "File:European Union Flags 2.jpg"}, "labor": {"commons": "File:Silicon wafer researcher.jpg"},
     "wafer": {"commons": "File:Silicon Wafer 20190210.jpg"}, "weisseshaus": {"query": "White House north facade"}}
os.makedirs("proben/looks/fotos", exist_ok=True)
out = json.load(open('proben/looks/fotos.json')) if os.path.exists('proben/looks/fotos.json') else {}
for n, (k, m) in enumerate(Z.items()):
    try:
        r = media.photo(m, "proben/looks/fotos", k)
    except Exception as e:
        print(k, e); continue
    if r:
        r["file"] = f"proben/looks/fotos/m{k}_photo.jpg"; out[k] = r; print(k, r["credit"], r["page"])
json.dump(out, open("proben/looks/fotos.json", "w"), ensure_ascii=False, indent=1)
