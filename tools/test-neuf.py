#!/usr/bin/env python3
"""Tests des adresses de l'interface (server.page_statique) : actuelle sur /, nouvelle sur /neuf/. Aucun serveur lancé, aucune machine
contactée.

Lancer :  python3 -I tools/test-neuf.py
Sortie :  une ligne par test, code retour 1 au premier échec.
"""
import os
import sys

os.environ["INFRADASH_STAGING"] = "1"   # importer server.py ne doit rien écrire ni notifier
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import server  # noqa: E402

CAS = [   # (adresse demandée, (fichier sous static/, redirection))
    ("/", ("/index.html", None)),
    ("/index.html", ("/index.html", None)),
    ("/kiosk", ("/kiosk.html", None)),
    ("/kiosk/", ("/kiosk.html", None)),
    ("/neuf", ("", "/neuf/")),               # sans la barre finale, les liens relatifs de la page viseraient static/ au lieu de static/neuf/
    ("/neuf/", ("/neuf/index.html", None)),
    ("/neuf/js/app.js", ("/neuf/js/app.js", None)),
    ("/js/core.js", ("/js/core.js", None)),
]
CAS_REGLAGES = [   # (adresse, réglages après le « ? », résultat) : la redirection ne doit pas perdre ?mesure=1
    ("/neuf", "mesure=1", ("", "/neuf/?mesure=1")),
    ("/neuf/", "mesure=1", ("/neuf/index.html", None)),
]
for demande, reglages, attendu in [(d, "", a) for d, a in CAS] + CAS_REGLAGES:
    lu = server.page_statique(demande, reglages)
    print(("ok    " if lu == attendu else "ÉCHEC ") + f"{demande} -> {lu}")
    if lu != attendu:
        sys.exit(1)
print(f"{len(CAS) + len(CAS_REGLAGES)} tests passés.")
