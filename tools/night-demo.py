#!/usr/bin/env python3
"""Rejoue l'opérateur de nuit sur une fenêtre du journal réel et affiche chaque étape (faits, réponse brute, compte rendu relu).

@author : Jeff Pomponne

Lecture seule : lit un journal d'événements et la crontab déjà collectée par le dashboard, interroge Ollama (mêmes garde-fous
GPU et même verrou que le dashboard). N'écrit rien, n'exécute rien sur les machines.

Exemples :
  python3 -I tools/night-demo.py --from "2026-11-22 06:30" --to "2026-11-22 07:30"
  python3 -I tools/night-demo.py --from "2026-11-21 22:00" --to "2026-11-22 06:45" --no-llm     # faits seulement
Options : --events <fichier events.jsonl>   --state-url <http://127.0.0.1:7070>   --model <nom Ollama>   --json
"""
import argparse
import json
import os
import sys
import urllib.request
from datetime import datetime

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
from infradash import night  # noqa: E402
from infradash.util import TZ  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="Démo de l'opérateur de nuit sur le journal réel")
    ap.add_argument("--from", dest="t0", required=True, help='début, "AAAA-MM-JJ HH:MM"')
    ap.add_argument("--to", dest="t1", required=True, help='fin, "AAAA-MM-JJ HH:MM"')
    ap.add_argument("--events", default=os.path.join(BASE, "data", "events.jsonl"))
    ap.add_argument("--state-url", default="http://127.0.0.1:7070", help="dashboard d'où lire la crontab du NAS")
    ap.add_argument("--model", default=None)
    ap.add_argument("--no-llm", action="store_true", help="s'arrêter aux faits qualifiés")
    ap.add_argument("--json", action="store_true", help="sortie JSON complète")
    a = ap.parse_args()
    t0, t1 = (datetime.strptime(x, "%Y-%m-%d %H:%M").replace(tzinfo=TZ).timestamp() for x in (a.t0, a.t1))
    with open(a.events) as f:
        events = [json.loads(l) for l in f if l.startswith("{")]
    crons = []
    try:
        with urllib.request.urlopen(a.state_url + "/api/state", timeout=10) as r:
            crons = ((json.load(r).get("slow") or {}).get("nas_sched") or {}).get("crons") or []
    except Exception as e:  # noqa
        print(f"(crontab du NAS non lue : {type(e).__name__} — les tâches planifiées ne seront pas citées)", file=sys.stderr)
    facts = night.qualify(events, t0, t1, crons)
    n_raw = sum(1 for e in events if t0 < e.get("t", 0) <= t1)
    if not a.json:
        print(f"=== 1. Faits qualifiés : {n_raw} événements bruts → {len(facts)} faits")
        for f in facts:
            print("  " + night.fact_line(f))
    if a.no_llm:
        return
    res = night.interpret(facts, t0, t1, model=a.model)
    if a.json:
        print(json.dumps({"facts": facts, "result": res}, ensure_ascii=False, indent=1))
        return
    if res.get("raw"):
        print("\n=== 2. Réponse brute du modèle (" + res["model"] + ", " + json.dumps(res["stats"]) + ")")
        print(res["raw"])
    print("\n=== 3. Compte rendu relu par le code")
    print(f"État : {res['etat'].upper()}   IA : {'oui' if res['ia'] else 'non — ' + res['raison']}   Escalade : {'oui' if res['escalade'] else 'non'}")
    print(f"Résumé : {res['resume']}")
    for i in res["incidents"]:
        print(f"\n  [{i['gravite']}] {i['titre']}   (faits {', '.join(i['faits'])} ; confiance {i['confiance']} ; {i['source']})")
        print(f"     cause  : {i['cause_probable'] or '—'}")
        print(f"     action : {i['action'] or '—'}")
    print(f"\nContrôle : {json.dumps(res['controle'], ensure_ascii=False)}")


if __name__ == "__main__":
    main()
