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
print(f"{NB[0]} tests passés.")
