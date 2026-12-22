"""Lädt freie Fotos für die Look-Proben (nur im Arbeitszweig)."""
import json, os, sys
sys.path.insert(0, "engine")
import media
Z = {"tower": {"commons": "File:Commerzbank Tower and Frankfurt banking skyline (2025).jpg"},
     "orcel": {"commons": "File:Andrea Orcel.jpg", "wiki": "Andrea Orcel", "portrait": True},
     "filiale": {"commons": "File:Commerzbank HH-Altstadt01.jpg"},
     "duesseldorf": {"commons": "File:Commerzbank Düsseldorf, November 2026 (1).jpg"},
     "karte": {"query": "girocard Bankkarte"}, "karten2": {"query": "credit cards close-up"},
     "automat": {"query": "Geldautomat Commerzbank"}, "hvb": {"query": "HypoVereinsbank Filiale"},
     "hvb2": {"query": "Hypo-Haus München"}, "euro": {"query": "Euro banknotes"}, "unicredit": {"query": "UniCredit Bank branch"}}
os.makedirs("proben/looks/fotos", exist_ok=True)
out = {}
for n, (k, m) in enumerate(Z.items()):
    try:
        r = media.photo(m, "proben/looks/fotos", k)
    except Exception as e:
        print(k, e); continue
    if r:
        r["file"] = f"proben/looks/fotos/m{k}_photo.jpg"; out[k] = r; print(k, r["credit"], r["page"])
json.dump(out, open("proben/looks/fotos.json", "w"), ensure_ascii=False, indent=1)
