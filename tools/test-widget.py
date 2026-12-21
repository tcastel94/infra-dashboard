#!/usr/bin/env python3
"""Tests du résumé pour le widget iPhone (infradash/widget.py) et du dernier téléchargement (infradash/media.py).
Exemples écrits à la main, aucune machine contactée (un faux Sonarr local répond aux requêtes de media.py).

@author : Jeff Pomponne

Lancer :  python3 -I tools/test-widget.py
Sortie :  une ligne par test, code retour 1 au premier échec.
"""
import json
import os
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from infradash import media, widget  # noqa: E402
from infradash.config import WIDGET_IPS  # noqa: E402
from infradash.state import STATE  # noqa: E402

NB = [0]
NOW = time.time()


def check(name, cond):
    NB[0] += 1
    print(("ok    " if cond else "ÉCHEC ") + name)
    if not cond:
        sys.exit(1)


def dev(ip, **kw):
    return dict({"ip": ip, "alive": True, "name": "x", "is_new": False, "trusted": False, "first_seen": NOW - 9e6, "last_seen": NOW}, **kw)


def al(key, level="crit", **kw):
    return dict({"key": key, "level": level, "title": "titre", "host": "nas", "first_seen": NOW - 720, "acked": False}, **kw)


# --------------------------------------------------------------------------------------- machines
LIVE = [{"id": "nas", "ok": False, "known": True}, {"id": "clawhost", "ok": True, "known": True}, {"id": "homelab", "ok": True, "known": True},
        {"id": "ha", "ok": False, "known": False}]
etat = lambda devs, ok=True: {m["id"]: m["state"] for m in widget.machines(LIVE, devs, ok)}  # noqa: E731
e = etat([dev(WIDGET_IPS["tempo"])])
check("machines : ordre fixe", [m["id"] for m in widget.machines(LIVE, [], True)] == list(widget.ORDER))
check("machines : NAS en panne, clawhost en marche", e["nas"] == "down" and e["clawhost"] == "ok")
check("machines : jamais relevée = inconnue, pas en panne", e["ha"] == "unknown")
check("machines : PC éteint = normal", e["pc"] == "off" and e["tempo"] == "ok")
check("machines : tempo-pi absent = panne", etat([])["tempo"] == "down")
check("machines : inventaire trop vieux = inconnu", etat([], False)["pc"] == "unknown" and etat([], False)["tempo"] == "unknown")

# --------------------------------------------------------------------------------------- problèmes et failles
A = {"active": [al("container:binhex-jellyfin-1:unhealthy"), al("host-down:nas", title="NAS injoignable (SSH)", first_seen=NOW - 60),
                al("backup-offsite", "warn"), al("disk-status:disk3", acked=True), al("vuln:forgejo"), al("vuln:apt", "warn"), al("netscan:x", "warn")]}
p = widget.problems(A)
check("problèmes : critiques non acquittés, sans failles ni réseau", p["crit"] == 2 and p["warn"] == 1)
check("problèmes : le plus récent d'abord", p["items"][0]["title"] == "NAS injoignable")
check("problèmes : nom de conteneur lisible", p["items"][1]["title"] == "Jellyfin en mauvais état")
check("problèmes : pas encore calculés = None", widget.problems(None) is None)
S = {"generated_at": NOW, "actions": [{"id": "apt", "component": "Paquets", "max_score": 99}, {"id": "forgejo", "component": "forgejo", "kev": True,
                                                                                               "exposure": "internet", "host": "nas", "max_score": 80}]}
v = widget.vulns(A, S)
check("failles : seulement les urgentes", v["urgent"] == 1 and v["kev"] == 1 and v["items"][0] == {"name": "Forgejo", "host": "nas", "kev": True, "internet": True})
check("failles : libellés longs raccourcis", widget.nice("Unraid OS et composants intégrés") == "Unraid OS" and widget.nice("Paquets Debian (homelab)") == "Paquets Debian")
check("failles : acquittée = retirée", widget.vulns({"active": [al("vuln:forgejo", acked=True)]}, S)["urgent"] == 0)
check("failles : analyse absente = None, jamais « aucune faille »", widget.vulns(A, None) is None and widget.vulns(None, S) is None)

# --------------------------------------------------------------------------------------- réseau
D = [dev("192.0.2.1"), dev("192.0.2.2", is_new=True, first_seen=NOW - 100), dev("192.0.2.3", is_new=True, alive=False, last_seen=NOW - 3600),
     dev("192.0.2.4", is_new=True, alive=False, last_seen=NOW - 2 * 86400), dev("192.0.2.5", is_new=True, trusted=True)]
r = widget.lan(D, True, NOW)
check("réseau : en ligne", r["online"] == 3)
check("réseau : nouveaux présents ou vus depuis moins de 24 h, sans ceux de confiance", [i["ip"] for i in r["items"]] == ["192.0.2.2", "192.0.2.3"])
check("réseau : inventaire trop vieux = None", widget.lan(D, False, NOW) is None)

noms = {"Galaxy-Tab-A7": "Galaxy-Tab-A7", "Fabricant Radio Solutions Co.,Ltd. (02:00:00:00:00:10)": "Fabricant Radio Solutions", "android-5.home": "android-5",
        "0a1b2c3d-be00-b1d7-584c-000000000000.home": None, "02:00:00:00:00:10": None, "Appareil inconnu": None, "": None}
for brut, attendu in noms.items():
    check(f"réseau : nom « {brut[:24]} »", widget.device({"name": brut}) == attendu)
check("réseau : les appareils présents passent avant les absents, même plus anciens",
      widget.lan([dev("192.0.2.7", is_new=True, alive=False, first_seen=NOW - 10), dev("192.0.2.8", is_new=True, first_seen=NOW - 9e5)], True, NOW)["items"][0]["ip"] == "192.0.2.8")
titre = lambda s: widget._short({"key": "x", "title": s})  # noqa: E731
check("problèmes : pluriels lisibles", titre("3 domaine(s) public(s) en erreur") == "3 domaines publics en erreur" and titre("1 domaine(s) public(s) en erreur") == "1 domaine public en erreur")
check("problèmes : suffixe technique retiré", widget.nice("paperless-webserver") == "Paperless" and widget.nice("ao-match-web") == "Ao-match-web")

# --------------------------------------------------------------------------------------- téléchargements
SERIE = {"records": [{"date": "2026-12-16T20:32:00Z", "sourceTitle": "brut", "series": {"title": "Le phare"}, "episode": {"seasonNumber": 1, "episodeNumber": 4}}]}
FILM = {"records": [{"date": "2026-12-15T20:32:00Z", "movie": {"title": "Un film", "year": 2024}}]}
x = media.parse("sonarr", SERIE)
check("média : série", (x["title"], x["detail"], x["kind"]) == ("Le phare", "S01E04", "serie") and x["t"] == 1797453120.0)
check("média : film", media.parse("radarr", FILM)["detail"] == "2024")
check("média : réponse vide ou abîmée", all(media.parse("sonarr", b) is None for b in ({}, {"records": []}, None, {"records": [{"date": "?"}]})))
check("média : sans fiche série, titre brut", media.parse("sonarr", {"records": [{"date": "2026-12-16T20:32:00Z", "sourceTitle": "brut"}]})["title"] == "brut")

VU, MODE = [], {"code": 200}


class Faux(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        VU.append((self.path, self.headers.get("X-Api-Key")))
        self.send_response(MODE["code"])
        self.end_headers()
        self.wfile.write(json.dumps(SERIE).encode())


srv = HTTPServer(("127.0.0.1", 0), Faux)
threading.Thread(target=srv.serve_forever, daemon=True).start()
with tempfile.TemporaryDirectory() as tmp:
    media.CFG_FILE = os.path.join(tmp, "arr.json")
    media.run()
    check("média : sans fichier, éteint et sans erreur", STATE.get("slow", "media")["configured"] is False and STATE.get("slow", "media")["error"] is None)
    with open(media.CFG_FILE, "w") as f:
        json.dump({"sonarr": {"url": f"http://127.0.0.1:{srv.server_port}/", "key": "CLE-TEST"}}, f)
    media.run()
    m = STATE.get("slow", "media")
    check("média : lu chez Sonarr", m["last"]["title"] == "Le phare" and not m["errors"])
    check("média : clé dans l'en-tête, jamais dans l'adresse", VU[0][1] == "CLE-TEST" and "CLE-TEST" not in VU[0][0] and "eventType=3" in VU[0][0])
    check("média : clé absente de l'état publié", "CLE-TEST" not in json.dumps(m))
    MODE["code"] = 401
    media.run()
    m = STATE.get("slow", "media")
    check("média : clé refusée, dernier résultat gardé", m["errors"] == {"sonarr": "clé API refusée"} and m["last"]["title"] == "Le phare")
srv.shutdown()

# --------------------------------------------------------------------------------------- résumé complet
STATE.data = {"hosts": {}, "live": {}, "slow": {}}
b = widget.build()
check("résumé : au démarrage, rien n'est affirmé", b["problems"] is None and b["vulns"] is None and b["lan"] is None and b["download"] is None
      and all(m["state"] == "unknown" for m in b["machines"]))
STATE.set("derived", "alerts", A)
STATE.set("slow", "vulns", S)
STATE.set("slow", "lan_inventory", {"t": NOW, "devices": D})
STATE.set("live", "nas", {"t": NOW})
STATE.set("live", "nas_containers", [{"name": "a", "state": "running"}, {"name": "b", "state": "exited"}, {"name": "nexus", "state": "running"}])
STATE.set("live", "homelab_containers", [{"name": "c", "state": "running"}])
b = widget.build()
check("résumé : conteneurs actifs, sans ceux en retrait", b["containers"] == 2)
check("résumé : assemblé", b["v"] == 1 and b["problems"]["crit"] == 2 and b["vulns"]["kev"] == 1 and b["lan"]["unknown"] == 2)
check("résumé : court (moins de 4 Ko)", len(json.dumps(b)) < 4096)
print(f"{NB[0]} tests passés.")
