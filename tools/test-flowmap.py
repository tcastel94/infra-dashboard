#!/usr/bin/env python3
"""Tests de l'agrégation des pairs TCP (infradash/procfs.py : agg_peers) sur des exemples écrits à la main. Aucune machine contactée.

@author : Jeff Pomponne

Lancer :  python3 -I tools/test-flowmap.py
Sortie :  une ligne par test, code retour 1 au premier échec (utilisable comme test de non-régression).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from infradash import procfs  # noqa: E402

N = [0]


def check(name, cond):
    N[0] += 1
    print(("ok    " if cond else "ÉCHEC ") + name)
    if not cond:
        sys.exit(1)


a = procfs.agg_peers([("10.0.0.1", 445, 51000, 100.0, 10.0),
                      ("10.0.0.1", 52000, 445, 50.0, 5.0),
                      ("10.0.0.1", 22, 40000, 1.0, 2.0)])["10.0.0.1"]
check("débit sortant cumulé par pair", a["out"] == 151.0)
check("débit entrant cumulé par pair", a["in"] == 17.0)
check("nombre de connexions par pair", a["conns"] == 3)
check("connexions par port de service (le plus petit des deux ports)", a["ports"] == {445: 2, 22: 1})
check("octets par port de service", a["pbytes"] == {445: [150.0, 15.0], 22: [1.0, 2.0]})
check("aucune ligne, aucun pair", procfs.agg_peers([]) == {})
b = procfs.agg_peers([("10.0.0.1", 80, 50000, 1.0, 1.0), ("10.0.0.2", 80, 50001, 2.0, 2.0)])
check("deux pairs distincts, deux entrées", sorted(b) == ["10.0.0.1", "10.0.0.2"] and b["10.0.0.2"]["out"] == 2.0)
print(f"{N[0]} tests passés.")
