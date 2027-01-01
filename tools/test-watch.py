#!/usr/bin/env python3
"""Tests des règles de veille (infradash/watch.py) sur des exemples écrits à la main. Aucune machine contactée.

@author : Jeff Pomponne

Lancer :  python3 -I tools/test-watch.py
Sortie :  une ligne par test, code retour 1 au premier échec (utilisable comme test de non-régression).
"""
import inspect
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from infradash import alerts, config, journal, nas, night, watch  # noqa: E402

NOW = 1_800_000_000.0
N = [0]


def check(name, cond):
    N[0] += 1
    print(("ok    " if cond else "ÉCHEC ") + name)
    if not cond:
        sys.exit(1)


ATA = """Serial Number:    ZFN4R124
SMART overall-health self-assessment test result: PASSED
ID# ATTRIBUTE_NAME          FLAG     VALUE WORST THRESH TYPE      UPDATED  WHEN_FAILED RAW_VALUE
  5 Reallocated_Sector_Ct   0x0033   100   100   010    Pre-fail  Always       -       {r5}
187 Reported_Uncorrect      0x0032   100   100   000    Old_age   Always       -       0
194 Temperature_Celsius     0x0022   037   050   000    Old_age   Always       -       37 (0 20 0 0 0)
197 Current_Pending_Sector  0x0012   100   100   000    Old_age   Always       -       {r197}
199 UDMA_CRC_Error_Count    0x003e   200   200   000    Old_age   Always       -       {r199}
"""
NVME = """Serial Number:                       50026B768658A7B2
SMART overall-health self-assessment test result: PASSED
Critical Warning:                   0x00
Percentage Used:                    {wear}%
Media and Data Integrity Errors:    0
"""


def ata(r5=0, r197=0, r199=0):
    return watch.parse_smart(ATA.format(r5=r5, r197=r197, r199=r199))


# ----------------------------------------------------------------------------------------------- SMART
r = ata(r5=8, r199=3)
check("SMART : lecture d'une table ATA", r["serial"] == "ZFN4R124" and r["health"] == "PASSED" and r["attrs"] == {"5": 8, "187": 0, "197": 0, "199": 3})
check("SMART : lecture NVMe", watch.parse_smart(NVME.format(wear=3)) == {"serial": "50026B768658A7B2", "health": "PASSED", "attrs": {"media": 0}, "wear": 3})
check("SMART : disque en veille non lu", watch.parse_smart("Device is in STANDBY mode, exit(2)") is None)
check("SMART : sortie illisible ignorée", watch.parse_smart("smartctl: open failed") is None)

h = watch.smart_update(None, {"disk1": ata(r5=8)}, NOW)
check("SMART : premier relevé, compteur ancien et stable = rien", watch.smart_findings(h, NOW) == [])
h = watch.smart_update(h, {"disk1": None}, NOW + 3600)
check("SMART : la veille garde le dernier relevé", h["disks"]["disk1"]["attrs"]["5"] == 8 and h["disks"]["disk1"]["t"] == NOW)
h = watch.smart_update(h, {"disk1": ata(r5=16)}, NOW + 7200)
f = watch.smart_findings(h, NOW + 7200)
check("SMART : secteurs réalloués en hausse = critique", len(f) == 1 and f[0]["level"] == "crit" and "8 → 16" in f[0]["detail"])
check("SMART : clé d'alerte stable", alerts.insight_key(f[0], []) == "smart:disk1")
h2 = watch.smart_update(h, {"disk1": ata(r5=16)}, NOW + 8 * 86400)
check("SMART : la hausse s'efface après 7 jours sans récidive", watch.smart_findings(h2, NOW + 8 * 86400) == [])
h = watch.smart_update(watch.smart_update(None, {"d": ata()}, NOW), {"d": ata(r199=2)}, NOW + 60)
f = watch.smart_findings(h, NOW + 60)
check("SMART : CRC en hausse = attention + conseil câble", f[0]["level"] == "warn" and "câble" in f[0]["action"])
f = watch.smart_findings(watch.smart_update(None, {"d": ata(r197=4)}, NOW), NOW)
check("SMART : secteurs en attente = attention même stables", len(f) == 1 and f[0]["level"] == "warn")
f = watch.smart_findings(watch.smart_update(None, {"c": watch.parse_smart(NVME.format(wear=93))}, NOW), NOW)
check("SMART : usure NVMe ≥ 90 %", len(f) == 1 and "93 %" in f[0]["title"])
bad = watch.parse_smart(ATA.format(r5=0, r197=0, r199=0).replace("PASSED", "FAILED!"))
f = watch.smart_findings(watch.smart_update(None, {"d": bad}, NOW), NOW)
check("SMART : santé FAILED = critique", f[0]["level"] == "crit")
other = dict(ata(r5=50), serial="AUTRE")
h = watch.smart_update(watch.smart_update(None, {"d": ata(r5=8)}, NOW), {"d": other}, NOW + 60)
check("SMART : disque remplacé = pas de fausse hausse", watch.smart_findings(h, NOW + 60) == [])

# ----------------------------------------------------------------------------------------------- températures
S = [(NOW - 3000 + i * 300, {"disk6": 38 + (i if i < 8 else 8), "disk1": 30 + i // 3}) for i in range(11)]
tr = watch.temp_rises(S, NOW)
check("Température : +8 °C en moins d'1 h détecté", [x[0] for x in tr] == ["disk6"] and tr[0][1:3] == (38, 46))
check("Température : clé d'alerte", alerts.insight_key(watch.temp_findings(S, NOW)[0], []) == "disk-temp-rise:disk6")
check("Température : disque froid qui se réveille ignoré", watch.temp_rises([(NOW - 2000, {"d": 25}), (NOW, {"d": 33})], NOW) == [])
check("Température : historique trop court = pas de conclusion", watch.temp_rises([(NOW - 600, {"d": 40}), (NOW, {"d": 50})], NOW) == [])
check("Température : +5 °C sous le seuil", watch.temp_rises([(NOW - 2000, {"d": 40}), (NOW, {"d": 45})], NOW) == [])


# ----------------------------------------------------------------------------------------------- boucles
def ev(t, title):
    return {"t": t, "kind": "container", "title": title, "level": "warn", "host": "nas"}


E = [ev(NOW - 1500, "sonarr a redémarré"), ev(NOW - 900, "sonarr : running → exited"), ev(NOW - 300, "sonarr a redémarré"),
     ev(NOW - 200, "radarr a redémarré")]
lp = watch.restart_loops(E, NOW)
check("Boucle : 3 redémarrages en 30 min", len(lp) == 1 and lp[0][:2] == ("sonarr", 3))
check("Boucle : même clé que la règle Docker", alerts.insight_key(watch.loop_findings(E, NOW)[0], []) == "container:sonarr:restarting")
check("Boucle : 2 redémarrages ne suffisent pas", watch.restart_loops(E[:2], NOW) == [])
check("Boucle : 3 redémarrages étalés sur 2 h ignorés",
      watch.restart_loops([ev(NOW - 7000, "x a redémarré"), ev(NOW - 3500, "x a redémarré"), ev(NOW - 10, "x a redémarré")], NOW) == [])
mass = [ev(NOW - 600 + i * 20 + k * 100, f"c{i} a redémarré") for i in range(6) for k in range(3)]
check("Boucle : épisode collectif (auto-update, reboot) ignoré", watch.restart_loops(mass, NOW) == [])
check("Boucle : conteneur en cours de retrait ignoré", watch.restart_loops([ev(NOW - 60 * k, "nexus-db a redémarré") for k in range(4)], NOW) == [])
check("Boucle : oubliée 1 h après", watch.restart_loops(E, NOW + 3 * 3600) == [])
# deux rafales de même taille : c'est la plus récente qui compte. Sinon l'alerte s'éteint dès que la première a plus d'une heure, puis se
# rallume au plantage suivant (vu le 2026-12-31 : « résolue » trois fois en une demi-heure pour un conteneur qui plantait toujours)
deux = [ev(NOW - watch.LOOP_VISIBLE_S - 1200 + 60 * k, "x a redémarré") for k in range(3)] + [ev(NOW - 200 + 60 * k, "x a redémarré") for k in range(3)]
check("Boucle : à égalité, la rafale la plus récente", [r[0] for r in watch.restart_loops(deux, NOW)] == ["x"])
avant = [ev(NOW - watch.LOOP_VISIBLE_S - 1500 + 60 * k, "x a redémarré") for k in range(5)]
check("Boucle : une plus grosse rafale déjà oubliée ne cache pas celle en cours", watch.restart_loops(avant + deux[3:], NOW)[0][1] == 3)


# ----------------------------------------------------------------------------------------------- conteneur recréé ≠ conteneur qui plante
def ct(state, started, ident):
    return {"state": state, "started": started, "id": ident, "status": "Up 3 seconds", "image": "app:1.2"}


AVANT = {"app": ("running", "t1", "a" * 64)}
check("Conteneur relancé (même identifiant) : « a redémarré »", nas.container_events(AVANT, {"app": ct("running", "t2", "a" * 64)}) == [("warn", "app a redémarré", "Up 3 seconds")])
check("Conteneur recréé (autre identifiant) : dit comme tel", nas.container_events(AVANT, {"app": ct("running", "t2", "b" * 64)}) == [("warn", "Conteneur recréé : app", "app:1.2")])
check("Conteneur arrêté puis recréé entre deux relevés", nas.container_events({"app": ("exited", "t1", "a" * 64)}, {"app": ct("running", "t2", "b" * 64)}) == [("warn", "Conteneur recréé : app", "app:1.2")])
check("Conteneur recréé mais arrêté : le changement d'état reste signalé", nas.container_events(AVANT, {"app": ct("exited", "t2", "b" * 64)}) == [("crit", "app : running → exited", "Up 3 seconds")])
check("Identifiant court (inspect en échec) : pas une recréation", nas.container_events(AVANT, {"app": ct("running", "t1", "a" * 12)}) == [])
check("Rien de changé : aucun événement", nas.container_events(AVANT, {"app": ct("running", "t1", "a" * 64)}) == [])
check("Apparition et disparition", nas.container_events(AVANT, {"neuf": ct("running", "t2", "c" * 64)}) == [("info", "Nouveau conteneur : neuf", "app:1.2"), ("warn", "Conteneur supprimé : app", "")])
maj = [ev(NOW - 900 + 300 * k, "Conteneur recréé : app") for k in range(3)]
check("Boucle : trois mises à jour de suite n'en font pas une", watch.restart_loops(maj, NOW) == [])
plante = [ev(NOW - 1200 + 100 * k, "app a redémarré") for k in range(3)]
check("Boucle : effacée quand le conteneur est recréé", len(watch.restart_loops(plante, NOW)) == 1 and watch.restart_loops(plante + [ev(NOW - 60, "Conteneur recréé : app")], NOW) == [])
check("Boucle : la recréation d'un autre conteneur n'efface rien", len(watch.restart_loops(plante + [ev(NOW - 60, "Conteneur recréé : autre")], NOW)) == 1)
encore = [ev(NOW - 2000, "Conteneur recréé : app")] + plante
check("Boucle : le nouveau conteneur qui plante est signalé", len(watch.restart_loops(encore, NOW)) == 1)
jr = journal.build(NOW, [ev(NOW - 300 + 10 * k, f"Conteneur recréé : c{k}") for k in range(4)])["lines"]
check("Journal : mise à jour collective sur une seule ligne", len(jr) == 1 and jr[0]["title"].startswith("4 conteneurs recréés entre"))
check("Nuit : un conteneur recréé est en marche", next((up for rx, up in night._STATE_RX if rx.match("Conteneur recréé : app")), None) is True)

# ----------------------------------------------------------------------------------------------- Home Assistant
check("HA : tout va bien", watch.ha_findings(0, "") == [])
check("HA : une seule sonde ratée ne suffit pas", watch.ha_findings(1, "timeout") == [])
f = watch.ha_findings(2, "timeout")
check("HA : 2 sondes ratées = critique", f[0]["level"] == "crit" and alerts.insight_key(f[0], []) == "home-assistant")
check("HA : rattachée au réseau local, plus au NAS", f[0]["host"] == "lan" and f[0]["title"] == "Home Assistant ne répond plus")
check("HA : le conseil parle du boîtier, jamais de la VM",
      "boîtier" in f[0]["action"] and "VM" not in f[0]["title"] + f[0]["detail"] + f[0]["action"])
check("HA : plus de règle « VM arrêtée »", list(inspect.signature(watch.ha_findings).parameters) == ["fails", "last_error"]
      and not hasattr(config, "HA_VM_RX"))
check("HA : sonde par défaut sur le boîtier", "INFRADASH_HA_URL" in os.environ or config.HA_URL == "http://192.168.2.243:8123")
check("HA : le boîtier est la machine « ha », la VM n'en est plus une",
      config.KNOWN_IPS.get("192.168.2.243") == ("ha", "Home Assistant") and "192.168.2.240" not in config.KNOWN_IPS)

# ----------------------------------------------------------------------------------------------- instantanés
A = {"t": NOW - 86400, "containers": {"a": {"image": "x:1", "id": "111", "state": "running"}, "b": {"image": "y", "id": "222", "state": "running"},
                                      "c": {"image": "z:1", "id": "333", "state": "running"}},
     "space": {"cache": {"used": 500, "size": 1000}}}
B = {"t": NOW, "containers": {"a": {"image": "x:1", "id": "999", "state": "running"}, "c": {"image": "z:2", "id": "444", "state": "running"},
                              "d": {"image": "w", "id": "555", "state": "running"}},
     "space": {"cache": {"used": 620, "size": 1000}}}
d = watch.diff_snapshots(A, B)
check("Depuis hier : ajouté / supprimé", d["added"] == ["d"] and d["removed"] == ["b"])
check("Depuis hier : recréé (image mise à jour) et tag changé", d["recreated"] == ["a"] and d["image_changed"][0]["name"] == "c")
check("Depuis hier : espace disque", d["space"] == [{"name": "cache", "delta": 120, "pct": 62.0, "pct_before": 50.0}])
e = watch.diff_snapshots(A, {"t": NOW, "containers": {}, "space": {}})
check("Depuis hier : NAS illisible = aucun faux changement", not e["added"] and not e["removed"] and not e["space"])

print(f"\n{N[0]} tests passés.")
