#!/usr/bin/env python3
"""Tests des adresses de l'interface (server.page_statique) : / mène à /neuf/, l'ancienne reste sur /ancien/. Aucun serveur lancé, aucune machine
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
    ("/", ("", "/neuf/")),                   # la partie après le « # » (#vulns…) suit toute seule la redirection, dans le navigateur
    ("/index.html", ("", "/neuf/")),
    ("/ancien", ("", "/ancien/")),
    ("/ancien/", ("/index.html", None)),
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
    ("/", "demo=calme", ("", "/neuf/?demo=calme")),
    ("/ancien", "demo=calme", ("", "/ancien/?demo=calme")),
]
for demande, reglages, attendu in [(d, "", a) for d, a in CAS] + CAS_REGLAGES:
    lu = server.page_statique(demande, reglages)
    print(("ok    " if lu == attendu else "ÉCHEC ") + f"{demande} -> {lu}")
    if lu != attendu:
        sys.exit(1)

# --- historique de clawhost : ses mesures lues en SSH doivent partir vers VictoriaMetrics comme celles des deux autres machines ---
from infradash import vm  # noqa: E402
from infradash.state import STATE  # noqa: E402

envois = []


class _Reponse:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return b""


vm.urllib.request.urlopen = lambda req, timeout=0: envois.append(req.data.decode()) or _Reponse()   # rien ne sort de ce test
STATE.set("live", "clawhost", {"up": True, "ping": 0.4, "probes": [], "metrics": {"cpu": 5.1, "mem": 33, "load": [0.2], "rx": 1000, "tx": 2000}})
vm.push()
STATE.set("live", "clawhost", {"up": False, "ping": None, "probes": [], "metrics": None})
vm.push()
VM = [
    ("clawhost : processeur, mémoire et réseau envoyés", all(x in envois[0] for x in ('infradash_cpu_percent{host="clawhost"} 5.1', 'infradash_mem_percent{host="clawhost"} 33', 'infradash_net_rx_bytes{host="clawhost"} 1000'))),
    ("clawhost éteint : aucune mesure envoyée", "infradash_host_up" in envois[1] and 'infradash_cpu_percent{host="clawhost"}' not in envois[1]),
]
for nom, ok in VM:
    print(("ok    " if ok else "ÉCHEC ") + nom)
    if not ok:
        sys.exit(1)
print(f"{len(CAS) + len(CAS_REGLAGES) + len(VM)} tests passés.")
