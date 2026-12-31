#!/usr/bin/env python3
"""Tests de la file « À faire » : un bouton par ligne, vraies actions à la place de la ligne vague (infradash/todo.py).
Exemples écrits à la main, aucune machine contactée.

@author : Jeff Pomponne

Lancer :  python3 -I tools/test-todo.py
Sortie :  une ligne par test, code retour 1 au premier échec.
"""
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from infradash import todo  # noqa: E402
from infradash.state import STATE  # noqa: E402

NB, EVTS = [0], []
todo.TODO_FILE = os.path.join(tempfile.mkdtemp(), "todo.json")
STATE.event = lambda *a, **k: EVTS.append(a)   # rien n'est écrit dans data/


def check(name, cond):
    NB[0] += 1
    print(("ok    " if cond else "ÉCHEC ") + name)
    if not cond:
        sys.exit(1)


def act(aid, prio="basse", **k):
    return dict({"id": aid, "title": f"Mettre à jour {aid}", "component": aid, "host": "nas", "priority": prio, "kind": "nas-compose", "max_score": 10,
                 "commands": [f"docker compose pull {aid}"]}, **k)


def mt(iid, actions, auto=True, **k):
    return dict({"id": iid, "title": f"Lot {iid}", "titles": [f"Mettre à jour {a}" for a in actions], "actions": actions, "host": "nas", "auto": auto, "duration_min": 10,
                 "impact": "redémarre", "slots": [{"start": 1, "label": "vendredi 01:30"}]}, **k)


def axe(aid, **k):
    return dict({"id": aid, "title": f"Axe {aid}", "priority": "moyenne", "effort": "faible", "gain": 1, "detail": "d"}, **k)


ACTS = [act("forte", "haute"), act("a"), act("b"), act("c"), act("sans", commands=[], component="Truc")]
STATE.data = {"hosts": {}, "live": {}, "slow": {}, "derived": {}}
STATE.set("slow", "vulns", {"actions": ACTS})
STATE.set("derived", "scores", {"axes": [axe("vuln:forte"), axe("vuln-basse", title="Appliquer les corrections de priorité basse"), axe("netscan:unknown"), axe("offsite"),
                                         axe("smart")]})
STATE.set("derived", "actions", {"actions": {"s": {"title": "Lire SMART", "kind": "read", "available": True, "for": ["smart"]}}})


def lignes():
    return {i["key"]: i for i in todo.build()["items"]}


L = lignes()
check("sans créneaux calculés : la ligne vague reste, rien ne disparaît", "vuln-basse" in L)
check("chaque ligne a un bouton", all(i["btn"]["label"] for i in L.values()))

STATE.set("slow", "maint", {"items": [mt("forte", ["forte"]), mt("lot:nas:app:1", ["a", "b"]), mt("c", ["c"], auto=False)]})
todo._load()["vuln-basse"] = {"status": "done", "t": time.time(), "until": time.time() + 9e4, "title": "x", "host": "nas"}
L = lignes()
maj = [i for k, i in L.items() if k.startswith("maj:")]
check("ligne vague remplacée par les vraies actions", "vuln-basse" not in L and sorted(i["title"] for i in maj) == ["Lot c", "Lot lot:nas:app:1"])
check("le remplacement n'annonce pas « Corrigé »", not EVTS)
check("les corrections sans commande sont nommées", "Truc" in L["vuln-basse-main"]["title"] and L["vuln-basse-main"]["btn"]["label"] == "Étapes")
check("aucune correction basse perdue", all(any(f"Mettre à jour {a}" in str(i) for i in maj) for a in ("a", "b", "c")))
lot = next(i for i in maj if "lot:" in i["title"])
check("lot exécutable : « Lancer », avec le bon élément",
      lot["btn"]["kind"] == "run" and lot["runs"][0]["id"] == "lot:nas:app:1" and lot["runs"][0]["slot"] == "vendredi 01:30")
check("lot : commandes affichées", [s["cmd"] for s in lot["steps"] if s["cmd"]] == ["docker compose pull a", "docker compose pull b"])
check("action manuelle : « Étapes », jamais « Lancer »", next(i for i in maj if i["title"] == "Lot c")["btn"]["kind"] == "steps")
check("correction importante exécutable : « Lancer »", L["vuln:forte"]["btn"]["label"] == "Lancer")
check("appareils inconnus : « Valider »", L["netscan:unknown"]["btn"] == {"kind": "page", "label": "Valider", "page": "#lan"})
check("diagnostic disponible : « Vérifier »", L["smart"]["btn"]["label"] == "Vérifier")
check("rien d'exécutable : « Étapes »", L["offsite"]["btn"]["label"] == "Étapes")

STATE.set("derived", "agenda", {"entries": [{"id": "e", "item_id": "forte", "status": "planifié", "start": 1798763400}], "refused": {}})
check("créneau validé : l'heure à la place du bouton", lignes()["vuln:forte"]["btn"] == {"kind": "scheduled", "label": "Prévu 01/01 01:30"})
STATE.set("derived", "agenda", {"entries": [{"id": "e", "item_id": "forte", "status": "annulé", "start": 1}], "refused": {"lot:nas:app:1": time.time() + 9e4}})
L = lignes()
check("créneau annulé : « Lancer » revient", L["vuln:forte"]["btn"]["kind"] == "run")
check("proposition refusée : pas de « Lancer »", L[lot["key"]]["btn"]["kind"] == "steps")

STATE.set("slow", "maint", {"items": [mt("lot:nas:app:1", ["a", "b", "c"])]})
L = lignes()
check("lot au contenu différent : autre clé, un « ignoré » ne le cache pas", lot["key"] not in L and any(k.startswith("maj:") for k in L))
STATE.set("slow", "maint", {"items": [mt("restart:nas:web", ["restart:nas:web"])]})
STATE.set("derived", "alerts", {"active": [{"key": "container:web:unhealthy", "level": "crit", "title": "web : unhealthy", "host": "nas"}]})
check("conteneur en mauvais état : « Lancer » son redémarrage", lignes()["container:web:unhealthy"]["btn"]["kind"] == "run")
# --- lignes vagues vues sur l'écran réel (2026-12-30) ---
STATE.set("derived", "agenda", {})
STATE.set("derived", "scores", {"axes": []})
STATE.set("slow", "vulns", {"actions": []})
STATE.set("derived", "alerts", {"active": [{"key": "egress:new", "level": "warn", "title": "2 nouvelle(s) destination(s) depuis 24 h",
                                            "detail": "immich → GitHub (États-Unis); n8n, web → Acme (France ?)", "host": "nas"}]})
STATE.set("derived", "architect", {"facts": [
    {"level": "warn", "host": "lan", "title": "12 objets connectés partagent le réseau des serveurs", "evidence": "e", "fix": "f"},
    {"level": "warn", "host": "lan", "title": "7 appareil(s) apparu(s) sur le réseau et jamais validé(s)", "evidence": "e", "fix": "f"}]})
L = lignes()
e = L["egress:new"]
check("nouvelle destination : le titre dit qui parle à qui", e["title"] == "Vérifier 2 nouveaux flux sortants : immich → GitHub (États-Unis), et 1 autre")
check("nouvelle destination : « Voir » ouvre les flux", e["btn"] == {"kind": "page", "label": "Voir", "page": "#egress"})
check("nouvelle destination : constats séparés", len(e["facts"]) == 2)
i = L["architect:iot"]
check("objets connectés : le titre est l'action", i["title"] == "Isoler les 12 objets connectés sur un réseau séparé")
check("objets connectés : un projet de fond, pas « cette semaine »", i["urgency"] == "later")
check("appareils nouveaux : titre sans « (s) »", L["netscan:unknown"]["title"] == "Valider 7 appareils nouveaux sur le réseau")
STATE.set("derived", "alerts", {"active": [{"key": "egress:new", "level": "warn", "title": "1 nouvelle(s) destination(s) depuis 24 h", "detail": "", "host": "nas"}]})
check("nouvelle destination sans détail : titre correct quand même", lignes()["egress:new"]["title"] == "Vérifier un nouveau flux sortant")
STATE.set("derived", "alerts", {"active": []})
STATE.set("derived", "architect", {})


def retard(cid, host="nas"):
    return {"component_id": cid, "component": cid.upper(), "host": host, "status": "en retard"}


STATE.set("derived", "scores", {"axes": [axe("outdated", title="Rattraper les correctifs mineurs en retard"), axe("vuln:dk")]})
STATE.set("slow", "maint", {"items": [mt("dk", ["dk"], auto=False, blocked="sudo non configuré"), mt("lot:nas:app:1", ["x", "y"])]})
STATE.set("slow", "vulns", {"actions": [act("dk", "moyenne", component_ids=["runc"]), act("x", component_ids=["cx"], max_score=0), act("y", component_ids=["cy"], max_score=0)],
                            "eol": [retard("runc", "homelab"), retard("cx"), retard("cy"), retard("libre"), retard("seul", "homelab"),
                                    {"component_id": "vieux", "component": "V", "host": "nas", "status": "fin de vie"}]})
todo._load()["outdated"] = {"status": "done", "t": time.time(), "until": time.time() + 9e4, "title": "x", "host": "nas"}
n_evts, L = len(EVTS), lignes()
check("retards : la ligne vague disparaît", "outdated" not in L)
check("retards : le remplacement n'annonce pas « Corrigé »", len(EVTS) == n_evts)
check("retards déjà traités par une ligne : pas de doublon", not any("RUNC" in str(v) for v in L.values()))
lots = [v for k, v in L.items() if k.startswith("maj:")]
check("retards avec commande : une seule ligne par lot, « Lancer »", len(lots) == 1 and lots[0]["btn"]["kind"] == "run")
check("retards sans commande : nommés, par machine", L["outdated:nas"]["title"] == "Mettre à jour à la main : LIBRE" and L["outdated:homelab"]["host"] == "homelab")
check("correction non exécutable : la raison est donnée", L["vuln:dk"]["blocked"] == "sudo non configuré" and L["vuln:dk"]["btn"]["kind"] == "steps")
STATE.set("slow", "vulns", {"actions": []})
check("retards sans détail lisible : la ligne d'origine reste", "outdated" in lignes())
# --- doublons vus sur l'écran réel (2026-12-31) ---
STATE.set("slow", "maint", {"items": [mt("autre", ["autre"])]})
STATE.set("slow", "vulns", {"actions": [act("fs", commands=[], component="FlareSolverr", component_ids=["cfs"]), act("autre")],
                            "eol": [retard("cfs"), retard("seul")]})
STATE.set("derived", "scores", {"axes": [axe("vuln-basse"), axe("outdated")]})
L = lignes()
check("un composant traité à la main n'apparaît que dans une ligne", "FlareSolverr" in L["vuln-basse-main"]["title"] and "CFS" not in str(L["outdated:nas"]))
INST = {"level": "warn", "host": "nas", "title": "2 conteneur(s) instable(s) ou non sains", "evidence": "nexus-db (unhealthy), romm (unhealthy)", "fix": "f"}
STATE.set("derived", "scores", {"axes": []})
STATE.set("derived", "architect", {"facts": [INST]})
STATE.set("derived", "alerts", {"active": [{"key": "container:nexus-db:unhealthy", "level": "warn", "title": "nexus-db : unhealthy", "host": "nas"}]})
check("conteneurs instables : seuls ceux sans ligne à eux sont nommés", lignes()["architect:instables"]["title"] == "Stabiliser romm")
STATE.set("derived", "architect", {"facts": [dict(INST, evidence="nexus-db (unhealthy)")]})
check("conteneurs instables tous déjà listés : pas de ligne en double", "architect:instables" not in lignes())
STATE.set("derived", "architect", {"facts": [dict(INST, evidence="")]})
check("conteneurs instables sans nom lisible : la ligne reste", "architect:instables" in lignes())
STATE.set("derived", "architect", {})
STATE.set("derived", "alerts", {"active": []})
CDI = "cd /mnt/user/appdata/immich && docker compose pull && docker compose up -d"
SAUT = {"from": "3.4.3", "to": "4.0.1"}
STATE.set("slow", "vulns", {"actions": [act("srv", commands=[CDI], major=[dict(SAUT, component="Immich")], title="Passage : Immich 3.4.3 → 4.0.1"),
                                        act("ml", commands=[CDI], major=[dict(SAUT, component="Immich ML")], title="Passage : Immich ML 3.4.3 → 4.0.1"),
                                        act("autre", commands=[CDI], component="Autre")]})
STATE.set("slow", "maint", {"items": [mt("srv", ["srv"], auto=False, title="Passage : Immich 3.4.3 → 4.0.1", blocked="majeure"),
                                      mt("ml", ["ml"], auto=False, title="Passage : Immich ML 3.4.3 → 4.0.1", blocked="majeure"), mt("autre", ["autre"])]})
STATE.set("derived", "scores", {"axes": [axe("vuln-basse")]})
L = lignes()
sauts = [i for i in L.values() if i["title"].startswith("Passage")]
check("même saut de version, même projet : une seule ligne", len(sauts) == 1 and len(L) == 2)
check("la ligne regroupée garde les deux conteneurs", "Immich ML" in str(sauts[0]) and sauts[0]["blocked"] == "majeure")
from infradash.config import HOSTS  # noqa: E402
check("FitCoach abandonné (2026-12-31) : plus aucune sonde, donc plus de « Relancer FitCoach »", all(p["port"] != 8300 for p in HOSTS["clawhost"]["probes"]))
print(f"{NB[0]} tests passés.")
