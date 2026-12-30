#!/usr/bin/env python3
"""Tests de la prise en compte des jours rouges Tempo (infradash/tempo.py et ses effets sur les alertes, les diagnostics, la file
« À faire », la note et le rapport du matin). Exemples écrits à la main, aucune machine contactée (un faux tempo-pi local répond).

@author : Jeff Pomponne

Lancer :  python3 -I tools/test-tempo.py
Sortie :  une ligne par test, code retour 1 au premier échec.
"""
import json
import os
import sys
import tempfile
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from infradash import alerts, model, night, scores, tempo, todo, widget  # noqa: E402
from infradash.config import HOSTS  # noqa: E402
from infradash.state import STATE  # noqa: E402
from infradash.util import TZ  # noqa: E402

NB = [0]
TMP = tempfile.mkdtemp()
alerts.ALERTS_FILE, alerts.SETTINGS_FILE = os.path.join(TMP, "alerts.json"), os.path.join(TMP, "settings.json")
todo.TODO_FILE = os.path.join(TMP, "todo.json")
EVTS = []
STATE.event = lambda *a, **k: EVTS.append(a)   # rien n'est écrit dans data/


def check(name, cond):
    NB[0] += 1
    print(("ok    " if cond else "ÉCHEC ") + name)
    if not cond:
        sys.exit(1)


def brut(couleur="rouge", off=("nas", "clawhost"), on=False, annule=False, date="2026-12-30"):
    """Réponse de /api/status, au format de « tempo-power status --json »."""
    dev = lambda n, **k: dict({"name": n, "description": "", "enabled": True, "order": 10, "off_method": "ssh", "on_method": "wol", "state": "éteint"}, **k)  # noqa: E731
    return {"today": {"date": date, "color": couleur, "skipped": annule}, "tomorrow": {"date": "2026-12-31", "color": "inconnu", "skipped": False},
            "cycle": {"off": list(off), "on_done": on}, "devices": [dev("nas"), dev("clawhost"), dev("ampli", enabled=False)]}


def a(hm, jour=30):
    h, m = hm.split(":")
    return datetime(2026, 12, jour, int(h), int(m), tzinfo=TZ).timestamp()


# --------------------------------------------------------------------------------------- lecture
st = tempo.parse(brut())
check("lecture : réponse complète", st["couleur"] == "rouge" and st["eteints"] == ["nas", "clawhost"] and st["pilotes"] == ["nas", "clawhost"] and not st["rallume"])
check("lecture : réponses abîmées refusées", all(tempo.parse(x) is None for x in (None, [], {}, {"today": {}}, {"today": {"date": "hier"}, "cycle": {"off": []}},
                                                                             {"today": {"date": "2026-12-30"}, "cycle": {"off": "nas"}})))
check("lecture : couleur inattendue = inconnu", tempo.parse(brut("mauve"))["couleur"] == "inconnu")

# --------------------------------------------------------------------------------------- verdicts
j = lambda hm, s=None, nom="nas", age=60, on_vu=None, jour=30: tempo.juger(nom, tempo.parse(s or brut()), age, a(hm, jour), on_vu)[0]  # noqa: E731
check("verdict : jour rouge, éteint par tempo-pi = prévu", j("13:55") == "prevu")
check("verdict : la phrase donne l'heure de retour", "rallumage à 22:00" in tempo.juger("nas", st, 60, a("13:55"))[1])
check("verdict : jour rouge mais pas éteint par tempo-pi = panne", j("13:55", brut(off=["clawhost"])) == "imprevu")
check("verdict : jour bleu = panne", j("13:55", brut("bleu", off=[])) == "imprevu")
check("verdict : extinction annulée = panne", j("13:55", brut(off=[], annule=True)) == "imprevu")
check("verdict : annulée, même à 05:35 = panne", j("05:35", brut(off=[], annule=True)) == "imprevu")
check("verdict : extinction en cours à 05:31", j("05:31", brut(off=[])) == "prevu" and j("06:01", brut(off=[])) == "imprevu" and j("05:29", brut(off=[])) == "imprevu")
check("verdict : appareil non piloté, pas d'indulgence à 05:31", j("05:31", brut(off=[]), nom="autre") == "imprevu")
check("verdict : éteint à la main par tempo-pi un jour bleu = prévu", j("13:55", brut("bleu")) == "prevu")
check("verdict : rallumage pas fait à 22:45 = retard", j("22:44") == "prevu" and j("22:45") == "retard")
check("verdict : rallumage fait, délai puis retard", j("22:10", brut(on=True), on_vu=a("22:08")) == "prevu" and j("22:30", brut(on=True), on_vu=a("22:08")) == "retard")
check("verdict : tempo-pi muet = à confirmer, jamais prévu", tempo.juger("nas", None, 0, a("13:55"))[0] == "a_confirmer" and j("13:55", age=901) == "a_confirmer")
check("verdict : relevé de la veille = à confirmer", j("00:05", jour=31) == "a_confirmer")

# --------------------------------------------------------------------------------------- lecture par le réseau
MODE, VU = {"code": 200}, []


class Faux(BaseHTTPRequestHandler):
    def log_message(self, *x):
        pass

    def do_GET(self):
        VU.append((self.command, self.path, self.headers.get("Authorization")))
        self.send_response(MODE["code"])
        if MODE["code"] == 302:
            self.send_header("Location", "/ailleurs")
        self.end_headers()
        self.wfile.write(json.dumps(brut()).encode())


srv = HTTPServer(("127.0.0.1", 0), Faux)
threading.Thread(target=srv.serve_forever, daemon=True).start()
tempo.URL = f"http://127.0.0.1:{srv.server_port}/api/status"
tempo.CFG_FILE = os.path.join(TMP, "tempo.json")
tempo.run()
check("réseau : un seul GET, sans mot de passe s'il n'y a pas de réglage", VU == [("GET", "/api/status", None)] and STATE.get("slow", "tempo")["ok"])
with open(tempo.CFG_FILE, "w") as f:
    json.dump({"user": "u", "password": "SECRET-TEST"}, f)
tempo.run()
check("réseau : mot de passe envoyé, jamais publié", VU[-1][2].startswith("Basic ") and "SECRET-TEST" not in json.dumps(STATE.snapshot()))
MODE["code"] = 401
tempo.run()
check("réseau : mot de passe refusé, dit clairement", "mot de passe" in STATE.get("slow", "tempo")["error"])
MODE["code"], n = 302, len(VU)
tempo.run()
check("réseau : redirection non suivie", len(VU) == n + 1 and not STATE.get("slow", "tempo")["ok"])
srv.shutdown()

# --------------------------------------------------------------------------------------- effets : jour rouge, NAS et clawhost éteints
AUJ = datetime.now(TZ).strftime("%Y-%m-%d")
prevu_vrai = tempo.juger


def scenario(etat):
    """Impose le verdict : les effets ne dépendent pas de l'heure à laquelle le test est lancé."""
    tempo.juger = lambda *x, **k: (etat, "phrase")


scenario("prevu")
STATE.data = {"hosts": {}, "live": {}, "slow": {}}
STATE.set("live", "homelab", {"t": time.time()})
STATE.set("live", "nas", {"down": True, "error": "timeout", "t": time.time()})
STATE.set("live", "clawhost", {"up": False, "ip": HOSTS["clawhost"]["ip"], "t": time.time()})
PUB = [{"domain": f"d{i}.example", "backend": HOSTS["nas"]["ip"], "port": "80", "ok": False, "code": None, "ms": 5} for i in range(11)]
STATE.set("slow", "public", {"endpoints": PUB, "t": time.time()})
STATE.set("slow", "homepage_links", {"links": [{"url": "x", "host": HOSTS["nas"]["ip"], "port": 1, "ok": False, "ms": None}]})
STATE.set("slow", "watch", {"findings": [{"level": "crit", "host": "nas", "title": "Home Assistant ne répond pas", "detail": "", "action": "", "tag": "x"}],
                            "ha": {"fails": 9}})


def titres():
    return " | ".join(i["title"] for i in model.build_insights())


check("diagnostics : plus aucun faux domaine orphelin", "orphelin" not in titres() and "en erreur" not in titres())
check("diagnostics : ni liens morts, ni Home Assistant", "liens morts" not in titres() and "lien(s) morts" not in titres() and "Home Assistant" not in titres())

STATE.set("derived", "insights", [])
actives = lambda: {x["key"] for x in STATE.get("derived", "alerts")["active"]}  # noqa: E731
alerts.run(), alerts.run(), alerts.run()
check("alertes : arrêt prévu = aucune alerte", not actives())
c = scores._Ctx()
scores._r_hosts(c)
check("note : aucune pénalité", not c.items)
ms = {m["id"]: m for m in night.live()["machines"]}
check("écran de la cuisine : arrêt prévu, Home Assistant compris", ms["nas"]["prevu"] and ms["clawhost"]["prevu"] and ms["ha"]["prevu"] and not ms["homelab"]["prevu"])
w = {m["id"]: m["state"] for m in widget.machines(night.live()["machines"], [], True)}
check("widget : éteint, pas en panne", w["nas"] == w["clawhost"] == w["ha"] == "off")
f, _ = night._outages([{"t": time.time() - 3600, "title": "NAS injoignable (SSH)", "host": "nas"}], time.time())
check("rapport du matin : information, pas critique", f[0]["level"] == "info" and "éteint depuis" in f[0]["txt"])
tempo.publier()
check("interface : verdicts publiés", STATE.get("derived", "tempo")["hosts"]["nas"]["etat"] == "prevu")

# --------------------------------------------------------------------------------------- effets : vraie panne
scenario("imprevu")
alerts.run()
check("alertes : confirmée sur deux passages", not actives())
alerts.run()
check("alertes : arrêt non prévu = alerte", {"host-down:nas", "host-down:clawhost"} <= actives())
scenario("a_confirmer")
alerts.run()
check("alertes : tempo-pi muet, l'alerte reste", "host-down:nas" in actives())
c = scores._Ctx()
scores._r_hosts(c)
check("note : pénalité", len(c.items) == 2)
STATE.set("derived", "scores", {"axes": [{"id": "host-nas", "title": "Remettre le NAS en service", "priority": "haute", "effort": "moyen", "gain": 5}]})
cles = [k for it in todo.build()["items"] for k in it["members"]]
check("à faire : la panne n'apparaît qu'une fois", "host-down:nas" in cles and "host-nas" not in cles)
del EVTS[:]
scenario("prevu")
alerts.run()
check("alertes : arrêt confirmé prévu ensuite = alerte retirée", not actives())
check("alertes : retirée sans annoncer « résolue »", not any("résolue" in e[2] for e in EVTS) and any("Arrêt prévu" in e[2] for e in EVTS))

# --------------------------------------------------------------------------------------- effets : conseils en pause, puis retour
STATE.set("derived", "scores", {"axes": [{"id": "x-nas", "title": "Fermer un port", "priority": "haute", "effort": "faible", "gain": 1}]})
STATE.set("derived", "insights", [{"level": "warn", "host": "nas", "title": "sdb chaud : 50 °C"}, {"level": "warn", "host": "internet", "title": "3 domaine(s) public(s) en erreur"},
                                  {"level": "warn", "host": "homelab", "title": "Problème du homelab"}])
alerts.run()
t = todo.build()
check("à faire : NAS et domaines publics en pause, le reste affiché", t["counts"]["suspended"] == 2 and "diag:homelab:problème du homelab" in [k for it in t["items"] for k in it["members"]])
STATE.set("derived", "insights", [])
for _ in range(4):
    alerts.run()
check("alertes : rien n'est « résolu » pendant l'arrêt", {"disk-temp:sdb", "npm-broken"} <= actives())
STATE.set("live", "nas", {"t": time.time(), "array": {"fsState": "Stopped"}})
check("retour : array arrêté, constats toujours en pause", tempo.indisponible("nas"))
check("retour : array arrêté depuis peu, rien n'est dit", not tempo.array_arrete())
check("retour : array arrêté depuis 2 min = passphrase à saisir", tempo.array_arrete(time.time() + 121))
tempo._S["array"] = time.time() - 300
ins = model.build_insights()
check("retour : diagnostic « passphrase »", any(i["title"] == "Array du NAS arrêté : passphrase à saisir" for i in ins))
STATE.set("derived", "insights", ins)
alerts.run()
check("retour : visible dans la file malgré la pause", "nas-array-locked" in [k for it in todo.build()["items"] for k in it["members"]])
STATE.set("live", "nas", {"t": time.time(), "array": {"fsState": "Started"}})
check("retour : 15 min avant de croire les constats", tempo.indisponible("nas") and not tempo.indisponible("nas", time.time() + 901))
check("retour : ensuite, les vrais domaines en erreur reviennent", [tempo._S["muet"].clear(), "orphelin" in titres()][1])
tempo.juger = prevu_vrai
print(f"{NB[0]} tests passés.")
