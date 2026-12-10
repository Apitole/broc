"""Lieux permanents où chiner (Emmaüs, ressourceries, dépôts-vente, boutiques solidaires).

Source : OpenStreetMap via l'API Overpass (données © contributeurs OpenStreetMap, licence ODbL).
Génère public/lieux.json. Lancé chaque semaine par .github/workflows/lieux.yml.
"""
import json, re, sys, time, datetime, pathlib, requests

SERVEURS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter",
            "https://maps.mail.ru/osm/tools/overpass/api/interpreter"]
REQUETE = r"""
[out:json][timeout:600];
area["ISO3166-1"="FR"][admin_level=2]->.fr;
(
  nwr["shop"~"^(second_hand|charity)$"](area.fr);
  nwr["name"~"emma[uü]s|ressourcerie|recyclerie|r[ée]emploi",i](area.fr);
  nwr["name"~"troc\\.?com|troc de l|trocante|stand.?buy.?me|happy troc|la trocante|troc'?occas|troc ?house|dépôt.?vente|depot.?vente",i](area.fr);
  nwr["brand"~"troc|stand.?buy.?me|trocante",i](area.fr);
);
out center tags;
"""
EXCLURE = re.compile(r"easy ?cash|cash converters|cash express|happy cash|librairie|bouquin|d[ée]j[aà] lus|lire\b|fripe|v[eê]tement|kilo|pu[eé]riculture|b[eé]b[eé]|jeux vid[eé]o|t[eé]l[eé]phon|smartphone|informatique|v[eé]lo|auto|moto|pneu|livre|disque|vinyle", re.I)

def type_de(nom, t):
    n = nom.lower()
    if re.search(r"troc|stand.?buy.?me", n): return "depot-vente"
    if re.search(r"emma[uü]s", n): return "emmaus"
    if re.search(r"ressourcerie|recyclerie|r[ée]emploi", n): return "ressourcerie"
    if t.get("shop") == "charity" or re.search(r"croix.rouge|secours|vestiboutique|solidaire|caritati", n): return "solidaire"
    if re.search(r"d[ée]p[oô]t|troc|cash|brocante|antiquit|occas", n): return "depot-vente"
    return "depot-vente" if t.get("shop") == "second_hand" else None

def adresse(t):
    rue = " ".join(x for x in [t.get("addr:housenumber"), t.get("addr:street")] if x)
    ville = " ".join(x for x in [t.get("addr:postcode"), t.get("addr:city")] if x)
    return ", ".join(x for x in [rue, ville] if x)

def main():
    data = None
    for url in SERVEURS:
        for essai in range(2):
            try:
                r = requests.post(url, data={"data": REQUETE}, timeout=900, headers={"User-Agent": "broc-carte/1.0 (carte des chines)"})
                if r.ok: data = r.json(); break
                print(url, r.status_code, file=sys.stderr)
            except Exception as e:
                print(url, e, file=sys.stderr)
            time.sleep(30)
        if data: break
    if not data: sys.exit("Overpass injoignable")
    vus, lieux = set(), []
    for el in data.get("elements", []):
        t = el.get("tags", {})
        nom = (t.get("name") or t.get("brand") or "").strip()
        if not nom or "clothes" in t or EXCLURE.search(nom): continue
        typ = type_de(nom, t)
        if not typ: continue
        lat = el.get("lat") or el.get("center", {}).get("lat"); lon = el.get("lon") or el.get("center", {}).get("lon")
        if lat is None or lon is None: continue
        cle = (nom.lower(), round(lat, 3), round(lon, 3))
        if cle in vus: continue
        vus.add(cle)
        lieux.append({"name": nom, "type": typ, "lat": round(lat, 5), "lon": round(lon, 5),
                      "city": t.get("addr:city", ""), "address": adresse(t), "hours": t.get("opening_hours", ""),
                      "website": t.get("website") or t.get("contact:website") or "", "phone": t.get("phone") or t.get("contact:phone") or ""})
    lieux.sort(key=lambda x: (x["type"], x["name"]))
    out = {"generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
           "source": "© contributeurs OpenStreetMap (ODbL)", "total": len(lieux),
           "par_type": {k: sum(1 for l in lieux if l["type"] == k) for k in ["emmaus", "ressourcerie", "depot-vente", "solidaire"]},
           "lieux": lieux}
    p = pathlib.Path(__file__).resolve().parent.parent / "public" / "lieux.json"
    p.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(len(lieux), "lieux", out["par_type"])

if __name__ == "__main__":
    main()
