"""Motore di Sinapsi: la parte deterministica del second brain.

Qui non c'è nessuna AI. Il motore ricorda, collega, programma i ripassi e trova
le lacune; spiegare e interrogare lo fa l'assistente che lo studente preferisce.
Lo stato (padronanza, ripassi) non è salvato: si ricalcola ogni volta dal diario.
"""
from __future__ import annotations

import json
import math
import os
import re
import unicodedata
from collections import Counter
from datetime import date, datetime, timedelta

from .vault import TIPI_COLLEGAMENTO, TIPI_NOTA, Vault, _scrivi_atomico, adesso, slug

MAI = "9999-12-31"   # "prossimo ripasso" delle note che non si ripassano

SOGLIA_PADRONANZA = 3.0   # sotto questa soglia un concetto è "debole"
SOGLIA_SUGGERITI = 0.12   # somiglianza minima per proporre un collegamento

_STOP = set("""
a ad al alla alle allo ai agli all anche avere che chi ci come con cosi cui da dal dalla
dalle dallo dai degli dei del della delle dello di dove due e ed era essere fa gli ha hanno
il in io la le lo loro ma me mi nei nel nella nelle nello noi non o ogni per piu poi puo
quale quando quanto quella quelle quello questa queste questo se si sia solo sono su sua
sul sulla sulle suo tra tu tutti tutto un una uno vi viene cioe quindi dunque ovvero detto
ad esempio essa esso the of and is to legge leggi teorema definizione formula vale
""".split())


def parole(testo: str) -> list:
    t = unicodedata.normalize("NFKD", testo or "")
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    uscita = []
    for p in re.findall(r"[a-z0-9]+", t):
        if len(p) < 3 or p in _STOP:
            continue
        if len(p) > 4:
            p = p.rstrip("aeiou") or p
        uscita.append(p[:6])
    return uscita


def _giorno(t: str) -> date:
    return datetime.fromisoformat(t).date()


def _stato_vuoto() -> dict:
    return {"padronanza": None, "verifiche": 0, "ripetizioni": 0, "facilita": 2.5,
            "intervallo": 0, "prossimo": None, "ultima": None, "errori": [], "storia": []}


def _applica_risposta(s: dict, voto: int, quando: str, errore: str = ""):
    """SM-2 (lo stesso schema di Anki) + padronanza come media mobile dei voti."""
    voto = max(0, min(5, int(voto)))
    s["padronanza"] = float(voto) if s["padronanza"] is None else round(
        0.6 * s["padronanza"] + 0.4 * voto, 2)
    if voto < 3:
        s["ripetizioni"], s["intervallo"] = 0, 1
    else:
        s["ripetizioni"] += 1
        s["intervallo"] = 1 if s["ripetizioni"] == 1 else 4 if s["ripetizioni"] == 2 \
            else min(3650, max(5, round(s["intervallo"] * s["facilita"])))   # mai oltre dieci anni
    s["facilita"] = round(max(1.3, s["facilita"] + 0.1 - (5 - voto) * (0.08 + (5 - voto) * 0.02)), 2)
    s["verifiche"] += 1
    s["ultima"] = quando
    s["prossimo"] = (_giorno(quando) + timedelta(days=s["intervallo"])).isoformat()
    s["storia"].append({"t": quando, "voto": voto})
    if errore and errore not in s["errori"]:
        s["errori"] = (s["errori"] + [errore])[-5:]


class Cervello:
    def __init__(self, radice):
        self.vault = Vault(radice)
        self.vault.prepara()

    # ------------------------------------------------------------------ stato
    def stati(self, concetti=None, eventi=None, fino_a: str = None) -> dict:
        concetti = self.vault.concetti() if concetti is None else concetti
        eventi = self.vault.eventi() if eventi is None else eventi
        stati = {cid: _stato_vuoto() for cid in concetti}
        for e in eventi:
            if fino_a and e["t"][:10] > fino_a:
                break
            if e["tipo"] == "risposta" and e.get("id") in stati:
                _applica_risposta(stati[e["id"]], e.get("voto", 0), e["t"], e.get("errore", ""))
        for cid, s in stati.items():
            if concetti[cid].get("tipo", "concetto") != "concetto":
                s["prossimo"] = MAI      # note libere: niente ripassi, niente lacune
            elif s["prossimo"] is None:  # mai verificato: da vedere il giorno dopo la creazione
                creato = (concetti[cid].get("creato") or "")[:10]
                try:
                    s["prossimo"] = (date.fromisoformat(creato) + timedelta(days=1)).isoformat()
                except ValueError:
                    s["prossimo"] = date.today().isoformat()
        return stati

    def _risolvi(self, riferimento: str, concetti: dict):
        if not riferimento:
            return None
        s = slug(riferimento)
        if s in concetti:
            return s
        for cid, c in concetti.items():
            if slug(c["titolo"]) == s:
                return cid
        return None

    # --------------------------------------------------------------- scrittura
    def aggiungi_concetto(self, titolo, materia, contenuto="", fonte="", prerequisiti=None,
                          collegamenti=None, tag=None, quando=None, tipo=None) -> dict:
        titolo, materia = str(titolo).strip(), str(materia).strip()
        if not titolo or not materia:
            raise ValueError("Servono almeno 'titolo' e 'materia'.")
        concetti = self.vault.concetti()
        cid = self._risolvi(titolo, concetti) or slug(titolo)
        esistente = concetti.get(cid)
        if esistente and slug(esistente["materia"]) != slug(materia):
            cid = slug(titolo + " " + materia)   # stesso titolo in un'altra materia
            esistente = concetti.get(cid)
        c = esistente or {"id": cid, "creato": quando or adesso(), "prerequisiti": [],
                          "collegamenti": [], "tag": []}
        c["titolo"], c["materia"] = titolo, (esistente or {}).get("materia", materia)
        if tipo:
            if tipo not in TIPI_NOTA:
                raise ValueError("Tipo non valido. Tipi: " + ", ".join(TIPI_NOTA))
            c["tipo"] = tipo
        c.setdefault("tipo", "concetto")
        if contenuto:
            c["testo"] = contenuto
        if fonte:
            c["fonte"] = fonte
        if tag:
            c["tag"] = sorted(set(c.get("tag", [])) | set(str(t).strip() for t in tag if str(t).strip()))
        mancanti = []
        for p in prerequisiti or []:
            pid = self._risolvi(p, concetti)
            if pid is None:
                mancanti.append(str(p))
            elif pid != cid and pid not in c["prerequisiti"]:
                if cid in self._antenati(pid, concetti):
                    mancanti.append("%s (scartato: creerebbe un ciclo)" % p)
                else:
                    c["prerequisiti"].append(pid)
        for voce in collegamenti or []:
            if isinstance(voce, dict):
                tipo, a = voce.get("tipo", "correlato"), voce.get("a", "")
            else:
                tipo, _, a = str(voce).partition(":")
                if not a:
                    tipo, a = "correlato", tipo
            aid = self._risolvi(a, concetti)
            tipo = tipo.strip() if tipo.strip() in TIPI_COLLEGAMENTO else "correlato"
            if aid is None:
                mancanti.append(str(a))
            elif aid != cid and not any(l["a"] == aid for l in c["collegamenti"]):
                c["collegamenti"].append({"tipo": tipo, "a": aid})
        self.vault.salva_concetto(c)
        self.vault.registra("aggiornato" if esistente else "concetto", quando=quando,
                            id=cid, materia=c["materia"])
        suggeriti = [x for x in self.trova_collegati(cid)["collegati"] if x["stato"] == "suggerito"]
        return {"id": cid, "nuovo": not esistente, "materia": c["materia"], "tipo": c["tipo"],
                "riferimenti_non_trovati": mancanti,
                "collegamenti_suggeriti": suggeriti[:4],
                "nota": "I suggeriti sono solo ipotesi: proponili allo studente e usa 'collega' "
                        "se li conferma."}

    def collega(self, da, a, tipo="correlato", quando=None) -> dict:
        concetti = self.vault.concetti()
        da_id, a_id = self._risolvi(da, concetti), self._risolvi(a, concetti)
        if not da_id or not a_id:
            raise ValueError("Concetto non trovato: %s" % (da if not da_id else a))
        if da_id == a_id:
            raise ValueError("Un concetto non si collega a se stesso.")
        c = concetti[da_id]
        if tipo == "prerequisito":      # 'da' è prerequisito di 'a'
            bersaglio = concetti[a_id]
            if a_id in self._antenati(da_id, concetti):
                raise ValueError("Collegamento rifiutato: creerebbe un ciclo di prerequisiti.")
            if da_id not in bersaglio["prerequisiti"]:
                bersaglio["prerequisiti"].append(da_id)
                self.vault.salva_concetto(bersaglio)
        else:
            if tipo not in TIPI_COLLEGAMENTO:
                tipo = "correlato"
            inverso = any(l["a"] == da_id for l in concetti[a_id]["collegamenti"])
            if not inverso and not any(l["a"] == a_id for l in c["collegamenti"]):
                c["collegamenti"].append({"tipo": tipo, "a": a_id})
                self.vault.salva_concetto(c)
        self.vault.registra("collegamento", quando=quando, da=da_id, a=a_id, legame=tipo)
        return {"ok": True, "da": da_id, "a": a_id, "tipo": tipo,
                "tra_materie": slug(c["materia"]) != slug(concetti[a_id]["materia"])}

    def registra_risposta(self, concetto, voto, domanda="", errore="", quando=None) -> dict:
        concetti = self.vault.concetti()
        cid = self._risolvi(concetto, concetti)
        if not cid:
            raise ValueError("Concetto non trovato: %s" % concetto)
        try:
            voto = int(voto)
        except (TypeError, ValueError):
            raise ValueError("Il voto deve essere un numero da 0 a 5.")
        if not 0 <= voto <= 5:
            raise ValueError("Il voto deve essere tra 0 (buio totale) e 5 (perfetto).")
        self.vault.registra("risposta", quando=quando, id=cid, voto=voto,
                            domanda=str(domanda)[:300], errore=str(errore)[:300])
        s = self.stati()[cid]
        return {"id": cid, "padronanza": s["padronanza"], "prossimo_ripasso": s["prossimo"],
                "verifiche": s["verifiche"]}

    def registra_sessione(self, materia, argomento="", minuti=0, note="", quando=None) -> dict:
        try:
            minuti = max(0, int(minuti or 0))
        except (TypeError, ValueError):
            minuti = 0
        self.vault.registra("sessione", quando=quando, materia=str(materia).strip(),
                            argomento=str(argomento)[:200], minuti=minuti, note=str(note)[:500])
        return {"ok": True}

    def imposta_esame(self, materia, data, quando=None) -> dict:
        try:
            giorno = date.fromisoformat(str(data)[:10])
        except ValueError:
            raise ValueError("Data non valida: usa il formato AAAA-MM-GG.")
        self.vault.registra("esame", quando=quando, materia=str(materia).strip(),
                            data=giorno.isoformat())
        return {"ok": True, "materia": materia, "data": giorno.isoformat()}

    def aggiungi_materiale_esame(self, materia, titolo, contenuto) -> dict:
        p = self.vault.salva_esame(materia, titolo, contenuto)
        return {"ok": True, "file": p.name}

    # ----------------------------------------------------------------- grafo
    def _antenati(self, cid, concetti) -> set:
        visti, coda = set(), list(concetti.get(cid, {}).get("prerequisiti", []))
        while coda:
            p = coda.pop()
            if p in visti or p not in concetti or p == cid:
                continue
            visti.add(p)
            coda.extend(concetti[p].get("prerequisiti", []))
        return visti

    def _discendenti(self, cid, concetti) -> set:
        figli = {}
        for k, c in concetti.items():
            for p in c.get("prerequisiti", []):
                figli.setdefault(p, []).append(k)
        visti, coda = set(), list(figli.get(cid, []))
        while coda:
            k = coda.pop()
            if k in visti or k == cid:
                continue
            visti.add(k)
            coda.extend(figli.get(k, []))
        return visti

    def archi(self, concetti) -> list:
        archi = []
        for cid, c in concetti.items():
            for p in c.get("prerequisiti", []):
                if p in concetti:
                    archi.append({"da": p, "a": cid, "tipo": "prerequisito"})
            for l in c.get("collegamenti", []):
                if l["a"] in concetti:
                    archi.append({"da": cid, "a": l["a"], "tipo": l["tipo"]})
        for a in archi:
            a["ponte"] = slug(concetti[a["da"]]["materia"]) != slug(concetti[a["a"]]["materia"])
        return archi

    # --------------------------------------------------------------- ricerca
    def _vettori(self, concetti):
        documenti = {}
        for cid, c in concetti.items():
            documenti[cid] = Counter(parole(c["titolo"]) * 3 + parole(" ".join(c.get("tag", []))) * 2
                                     + parole(c.get("testo", "")))
        n = max(1, len(documenti))
        df = Counter()
        for d in documenti.values():
            df.update(d.keys())
        idf = {p: math.log((n + 1) / (k + 0.5)) + 0.2 for p, k in df.items()}
        vettori = {}
        for cid, d in documenti.items():
            v = {p: (1 + math.log(f)) * idf[p] for p, f in d.items()}
            norma = math.sqrt(sum(x * x for x in v.values())) or 1.0
            vettori[cid] = {p: x / norma for p, x in v.items()}
        return vettori, idf

    def _vettore_testo(self, testo, idf):
        d = Counter(parole(testo))
        v = {p: (1 + math.log(f)) * idf[p] for p, f in d.items() if p in idf}
        norma = math.sqrt(sum(x * x for x in v.values())) or 1.0
        return {p: x / norma for p, x in v.items()}

    @staticmethod
    def _coseno(a, b):
        if len(a) > len(b):
            a, b = b, a
        return sum(x * b.get(p, 0.0) for p, x in a.items())

    def cerca(self, domanda, materia=None, massimo=8) -> list:
        concetti = self.vault.concetti()
        vettori, idf = self._vettori(concetti)
        q = self._vettore_testo(domanda, idf)
        stati = self.stati(concetti)
        trovati = []
        for cid, v in vettori.items():
            if materia and slug(concetti[cid]["materia"]) != slug(materia):
                continue
            p = self._coseno(q, v)
            if p > 0.03:
                trovati.append((p, cid))
        trovati.sort(reverse=True)
        return [self._scheda(concetti[cid], stati[cid], punteggio=round(p, 3))
                for p, cid in trovati[:max(1, int(massimo))]]

    def _scheda(self, c, s, oggi=None, **extra) -> dict:
        oggi = oggi or date.today().isoformat()
        scheda = {"id": c["id"], "titolo": c["titolo"], "materia": c["materia"],
                  "tipo": c.get("tipo", "concetto"),
                  "fonte": c.get("fonte", ""), "padronanza": s["padronanza"],
                  "verifiche": s["verifiche"],
                  "prossimo_ripasso": None if s["prossimo"] == MAI else s["prossimo"],
                  "da_ripassare": bool(s["prossimo"] and s["prossimo"] <= oggi),
                  "estratto": re.sub(r"\s+", " ", c.get("testo", ""))[:220]}
        scheda.update(extra)
        return scheda

    def leggi_concetto(self, riferimento) -> dict:
        concetti = self.vault.concetti()
        cid = self._risolvi(riferimento, concetti)
        if not cid:
            raise ValueError("Concetto non trovato: %s" % riferimento)
        c, s = concetti[cid], self.stati(concetti)[cid]
        return {"id": cid, "titolo": c["titolo"], "materia": c["materia"], "fonte": c.get("fonte", ""),
                "tipo": c.get("tipo", "concetto"), "tag": c.get("tag", []), "testo": c.get("testo", ""),
                "prerequisiti": c.get("prerequisiti", []), "collegamenti": c.get("collegamenti", []),
                "padronanza": s["padronanza"], "verifiche": s["verifiche"],
                "prossimo_ripasso": None if s["prossimo"] == MAI else s["prossimo"],
                "errori_tipici": s["errori"]}

    def trova_collegati(self, riferimento, materia=None, massimo=5, oggi=None) -> dict:
        """Collegamenti confermati + suggerimenti per somiglianza, con priorità alle altre materie."""
        oggi = oggi or date.today().isoformat()
        concetti = self.vault.concetti()
        if not concetti:
            return {"concetto": None, "collegati": [], "come_usarli": "Il cervello è ancora vuoto."}
        stati = self.stati(concetti)
        vettori, idf = self._vettori(concetti)
        cid = self._risolvi(riferimento, concetti)
        collegati, visti = [], set()

        def aggiungi(altro, tipo, stato, punteggio=None):
            if altro in visti or altro == cid or altro not in concetti:
                return
            visti.add(altro)
            c, s = concetti[altro], stati[altro]
            debole = c.get("tipo", "concetto") == "concetto" and (
                s["padronanza"] is None or s["padronanza"] < SOGLIA_PADRONANZA)
            collegati.append(self._scheda(
                c, s, oggi, tipo=tipo, stato=stato, punteggio=punteggio,
                altra_materia=bool(materia_qui) and slug(c["materia"]) != slug(materia_qui),
                ripassa_prima=debole or bool(s["prossimo"] and s["prossimo"] <= oggi)))

        if cid:
            materia_qui = materia or concetti[cid]["materia"]
            q = vettori[cid]
            for p in concetti[cid].get("prerequisiti", []):
                aggiungi(p, "prerequisito", "confermato")
            for l in concetti[cid].get("collegamenti", []):
                aggiungi(l["a"], l["tipo"], "confermato")
            for k, c in concetti.items():
                for l in c.get("collegamenti", []):
                    if l["a"] == cid:
                        aggiungi(k, l["tipo"], "confermato")
                if cid in c.get("prerequisiti", []):
                    aggiungi(k, "serve-per", "confermato")
        else:
            materia_qui = materia or ""
            q = self._vettore_testo(str(riferimento), idf)
        confermati = len(collegati)
        candidati = []
        for k, v in vettori.items():
            if k == cid or k in visti:
                continue
            p = self._coseno(q, v)
            if materia_qui and slug(concetti[k]["materia"]) != slug(materia_qui):
                p *= 1.25   # i ponti tra materie sono il motivo per cui esiste Sinapsi
            if p >= SOGLIA_SUGGERITI:
                candidati.append((p, k))
        candidati.sort(reverse=True)
        for p, k in candidati[:max(0, int(massimo))]:
            aggiungi(k, "somiglianza", "suggerito", round(p, 3))
        collegati = collegati[:confermati + max(0, int(massimo))]
        return {
            "concetto": cid,
            "collegati": collegati,
            "come_usarli": "Usa al massimo 1-2 rimandi, partendo dai 'confermati' e da quelli di "
                           "un'altra materia. Cita sempre la fonte. Se 'ripassa_prima' è vero, "
                           "richiama il concetto in 3 righe prima di usarlo. I 'suggeriti' sono "
                           "ipotesi: verifica che il legame sia reale prima di proporlo.",
        }

    # ---------------------------------------------------------------- lacune
    def lacune(self, materia=None, oggi=None) -> dict:
        oggi = oggi or date.today().isoformat()
        concetti = self.vault.concetti()
        stati = self.stati(concetti)

        def debole(k):
            p = stati[k]["padronanza"]
            return p is not None and p < SOGLIA_PADRONANZA

        voci = []
        for cid, c in concetti.items():
            if not debole(cid) or (materia and slug(c["materia"]) != slug(materia)):
                continue
            antenati = self._antenati(cid, concetti)
            cause = sorted(a for a in antenati if debole(a))
            non_verificati = [p for p in c.get("prerequisiti", [])
                              if p in stati and stati[p]["padronanza"] is None]
            blocca = sorted(self._discendenti(cid, concetti))
            voci.append({
                "id": cid, "titolo": c["titolo"], "materia": c["materia"],
                "padronanza": stati[cid]["padronanza"], "radice": not cause,
                "cause_probabili": [{"id": a, "titolo": concetti[a]["titolo"],
                                     "materia": concetti[a]["materia"],
                                     "padronanza": stati[a]["padronanza"]} for a in cause],
                "prerequisiti_mai_verificati": [{"id": p, "titolo": concetti[p]["titolo"]}
                                                for p in non_verificati],
                "blocca": [{"id": b, "titolo": concetti[b]["titolo"]} for b in blocca],
                "errori_tipici": stati[cid]["errori"],
            })
        voci.sort(key=lambda v: (not v["radice"], -len(v["blocca"]), v["padronanza"]))
        nel_filtro = [k for k, c in concetti.items()
                      if not materia or slug(c["materia"]) == slug(materia)]
        return {
            "lacune": voci,
            "mai_verificati": sum(1 for k in nel_filtro if stati[k]["padronanza"] is None
                                  and stati[k]["prossimo"] != MAI),
            "da_ripassare_oggi": sum(1 for k in nel_filtro if stati[k]["prossimo"] <= oggi),
            "come_leggerle": "Parti dalle lacune 'radice': sono deboli senza avere prerequisiti "
                             "deboli, quindi sistemarle sblocca i concetti in 'blocca'.",
        }

    def ripassi(self, materia=None, oggi=None, massimo=20) -> list:
        oggi = oggi or date.today().isoformat()
        concetti = self.vault.concetti()
        stati = self.stati(concetti)
        dovuti = [k for k, s in stati.items() if s["prossimo"] <= oggi
                  and (not materia or slug(concetti[k]["materia"]) == slug(materia))]
        dovuti.sort(key=lambda k: (stati[k]["padronanza"] if stati[k]["padronanza"] is not None else -1,
                                   stati[k]["prossimo"]))
        return [self._scheda(concetti[k], stati[k], oggi) for k in dovuti[:max(1, int(massimo))]]

    def esami(self, eventi=None, oggi=None) -> dict:
        oggi = oggi or date.today().isoformat()
        esami = {}
        for e in (self.vault.eventi() if eventi is None else eventi):
            if e["tipo"] == "esame" and e.get("materia") and e.get("data"):
                esami[slug(e["materia"])] = {"materia": e["materia"], "data": e["data"]}
        for x in esami.values():
            x["giorni"] = (date.fromisoformat(x["data"]) - date.fromisoformat(oggi)).days
        return esami

    def prepara_esame(self, materia, oggi=None) -> dict:
        oggi = oggi or date.today().isoformat()
        concetti = self.vault.concetti()
        stati = self.stati(concetti)
        miei = [k for k, c in concetti.items() if slug(c["materia"]) == slug(materia)]
        if not miei:
            raise ValueError("Nessun concetto per la materia '%s'." % materia)
        miei.sort(key=lambda k: stati[k]["padronanza"] if stati[k]["padronanza"] is not None else -1)
        verificati = [stati[k]["padronanza"] for k in miei if stati[k]["padronanza"] is not None]
        esame = self.esami(oggi=oggi).get(slug(materia))
        return {
            "materia": concetti[miei[0]]["materia"],
            "esame": esame,
            "concetti": len(miei),
            "mai_verificati": len(miei) - len(verificati),
            "padronanza_media": round(sum(verificati) / len(verificati), 2) if verificati else None,
            "dal_piu_debole": [dict(self._scheda(concetti[k], stati[k], oggi),
                                    errori_tipici=stati[k]["errori"]) for k in miei],
            "lacune": self.lacune(materia, oggi)["lacune"],
            "materiale_esame": self.vault.materiale_esame(materia),
            "come_usarlo": "Simula l'esame nello stile del materiale_esame se presente. Parti dai "
                           "concetti mai verificati e dai più deboli. Dopo ogni domanda chiama "
                           "registra_risposta.",
        }

    # ------------------------------------------------------------ panoramica
    def panoramica(self, oggi=None) -> dict:
        oggi = oggi or date.today().isoformat()
        concetti = self.vault.concetti()
        eventi = self.vault.eventi()
        stati = self.stati(concetti, eventi)
        esami = self.esami(eventi, oggi)
        materie = {}
        for cid, c in concetti.items():
            m = materie.setdefault(slug(c["materia"]), {"nome": c["materia"], "concetti": 0,
                                                        "verificati": 0, "_somma": 0.0,
                                                        "da_ripassare": 0, "note": 0})
            m["concetti"] += 1
            if c.get("tipo", "concetto") != "concetto":
                m["note"] += 1
            if stati[cid]["padronanza"] is not None:
                m["verificati"] += 1
                m["_somma"] += stati[cid]["padronanza"]
            if stati[cid]["prossimo"] <= oggi:
                m["da_ripassare"] += 1
        elenco = []
        for chiave, m in sorted(materie.items(), key=lambda x: x[1]["nome"]):
            m["padronanza_media"] = round(m.pop("_somma") / m["verificati"], 2) if m["verificati"] else None
            m["esame"] = esami.get(chiave)
            elenco.append(m)
        return {"oggi": oggi, "concetti": len(concetti), "materie": elenco,
                "da_ripassare_oggi": sum(m["da_ripassare"] for m in elenco),
                "giorni_di_fila": self._serie(eventi, oggi),
                "lacune": len(self.lacune(oggi=oggi)["lacune"]),
                "da_smistare": len(self.vault.inbox())}

    @staticmethod
    def _serie(eventi, oggi) -> int:
        giorni = {e["t"][:10] for e in eventi}
        g = date.fromisoformat(oggi)
        if g.isoformat() not in giorni:
            g -= timedelta(days=1)   # oggi non hai ancora studiato: la serie vale fino a ieri
        n = 0
        while g.isoformat() in giorni:
            n += 1
            g -= timedelta(days=1)
        return n

    # ------------------------------------------------- bozze
    AZIONI_BOZZA = ("aggiungi_nota", "collega", "registra_risposta", "ricorda")

    @staticmethod
    def _descrivi_bozza(b) -> str:
        d, a = b["dati"], b["azione"]
        if a == "aggiungi_nota":
            return "Nota: %s (%s)" % (d.get("titolo", ""), d.get("materia", ""))
        if a == "collega":
            return "Collegamento: %s ↔ %s (%s)" % (d.get("da", ""), d.get("a", ""), d.get("tipo") or "correlato")
        if a == "registra_risposta":
            return "Verifica: %s, voto %s/5" % (d.get("concetto", ""), d.get("voto"))
        return "Su di te: %s" % d.get("testo", "")

    def bozze(self) -> list:
        return [{"id": b["id"], "quando": b["t"], "cosa": self._descrivi_bozza(b),
                 "testo": str(b["dati"].get("contenuto") or b["dati"].get("errore") or "")[:600],
                 "problema": b.get("problema", "")} for b in self.vault.bozze()]

    def in_bozza(self, azione, dati, quando=None) -> dict:
        """Mette da parte una modifica: non tocca note, ripassi o lacune finché non è confermata."""
        if azione not in self.AZIONI_BOZZA:
            raise ValueError("Questa azione non si salva come bozza.")
        titoli = {slug(b["dati"].get("titolo", "")) for b in self.vault.bozze()
                  if b["azione"] == "aggiungi_nota"}
        concetti = self.vault.concetti()

        def esiste(x):
            if not self._risolvi(str(x), concetti) and slug(str(x)) not in titoli:
                raise ValueError("Concetto non trovato: %s" % x)

        if azione == "aggiungi_nota":
            if not str(dati["titolo"]).strip() or not str(dati["materia"]).strip():
                raise ValueError("Servono almeno 'titolo' e 'materia'.")
            if dati.get("tipo") and dati["tipo"] not in TIPI_NOTA:
                raise ValueError("Tipo non valido. Tipi: " + ", ".join(TIPI_NOTA))
        elif azione == "collega":
            esiste(dati["da"])
            esiste(dati["a"])
        elif azione == "registra_risposta":
            esiste(dati["concetto"])
            try:
                voto = int(dati["voto"])
            except (TypeError, ValueError):
                raise ValueError("Il voto deve essere un numero da 0 a 5.")
            if not 0 <= voto <= 5:
                raise ValueError("Il voto deve essere tra 0 (buio totale) e 5 (perfetto).")
        elif not str(dati["testo"]).strip():
            raise ValueError("Niente da ricordare: il testo è vuoto.")
        b = self.vault.salva_bozza(azione, dati, quando)
        r = {"bozza": b["id"], "cosa": self._descrivi_bozza(b), "bozze_in_attesa": len(self.vault.bozze()),
             "nota": "Salvato come bozza: non conta finché lo studente non conferma."}
        if azione == "aggiungi_nota":
            r["riferimenti_non_trovati"] = [str(p) for p in dati.get("prerequisiti") or []
                                            if not self._risolvi(str(p), concetti) and slug(str(p)) not in titoli]
            testo = "%s %s" % (dati["titolo"], dati.get("contenuto") or "")
            r["collegamenti_suggeriti"] = [x for x in self.trova_collegati(testo, dati["materia"])["collegati"]][:4]
        return r

    def _applica_bozza(self, b):
        d, t = b["dati"], b["t"]
        if b["azione"] == "aggiungi_nota":
            self.aggiungi_concetto(d["titolo"], d["materia"], d.get("contenuto", ""), d.get("fonte", ""),
                                   d.get("prerequisiti"), d.get("collegamenti"), d.get("tag"),
                                   quando=t, tipo=d.get("tipo"))
        elif b["azione"] == "collega":
            self.collega(d["da"], d["a"], d.get("tipo") or "correlato", quando=t)
        elif b["azione"] == "registra_risposta":
            self.registra_risposta(d["concetto"], d["voto"], d.get("domanda", ""), d.get("errore", ""), quando=t)
        elif b["azione"] == "ricorda":
            self.ricorda(d["testo"], d.get("origine") or "detto da te", quando=t)
        else:
            raise ValueError("Azione sconosciuta: %s" % b["azione"])

    def _scegli_bozze(self, ids):
        voci = self.vault.bozze()
        if ids is None:
            return voci
        if not isinstance(ids, list):
            raise ValueError("Indica un elenco di bozze.")
        return [b for b in voci if b["id"] in ids]

    def conferma_bozze(self, ids=None, tranne=None) -> dict:
        """ids=None: tutte. Una bozza che non riesce resta in attesa con il suo problema."""
        fatte, problemi = [], []
        for b in self._scegli_bozze(ids):
            if b["id"] in (tranne or []):
                continue
            presa = self.vault.prendi_bozza(b["id"])
            if presa is None:
                continue
            try:
                self._applica_bozza(b)
            except Exception as e:
                # gli errori di file contengono il percorso del computer: non va salvato
                problema = (e.strerror or "errore di file") if isinstance(e, OSError) else str(e)
                b["problema"] = problema
                _scrivi_atomico(presa.with_suffix(".json"), json.dumps(b, ensure_ascii=False, indent=1))
                presa.unlink()
                problemi.append({"id": b["id"], "cosa": self._descrivi_bozza(b), "problema": problema})
                continue
            presa.unlink()
            fatte.append(self._descrivi_bozza(b))
        return {"confermate": fatte, "non_riuscite": problemi, "ancora_in_bozza": self.bozze()}

    def scarta_bozze(self, ids) -> dict:
        """Non cancella: sposta in bozze/scartate."""
        if not isinstance(ids, list):
            raise ValueError("Indica quali bozze scartare.")
        fatte = []
        for b in self._scegli_bozze(ids):
            presa = self.vault.prendi_bozza(b["id"])
            if presa is None:
                continue
            cartella = self.vault.dir_bozze / "scartate"
            cartella.mkdir(exist_ok=True)
            os.replace(presa, cartella / (b["id"] + ".json"))
            fatte.append(self._descrivi_bozza(b))
        return {"scartate": fatte, "ancora_in_bozza": self.bozze()}

    # ------------------------------------------------- cervello attivo
    def cattura(self, testo, titolo="", quando=None) -> dict:
        """Butta dentro un pensiero o un appunto grezzo: si smista dopo."""
        nome = self.vault.cattura(testo, titolo, quando)
        self.vault.registra("cattura", quando=quando, file=nome,
                            titolo=(titolo or str(testo).strip().splitlines()[0])[:80])
        return {"ok": True, "file": nome, "da_smistare": len(self.vault.inbox())}

    def archivia_cattura(self, file) -> dict:
        return {"ok": True, "spostato_in": self.vault.archivia(file),
                "nota": "L'originale è conservato. Usalo come 'fonte' delle note che ne ricavi."}

    def ricorda(self, testo, origine="detto da te", quando=None) -> dict:
        """Memoria di chi studia: come impara, cosa sbaglia, obiettivi. Sempre con l'origine."""
        riga = self.vault.aggiungi_profilo(testo, origine, quando)
        self.vault.registra("ricorda", quando=quando, testo=str(testo)[:200])
        return {"ok": True, "riga": riga}

    def chiudi(self, materia, fatto="", prossimo_passo="", minuti=0, note="", quando=None) -> dict:
        """Chiude una sessione e lascia scritto da dove ripartire la prossima volta."""
        try:
            minuti = max(0, int(minuti or 0))
        except (TypeError, ValueError):
            minuti = 0
        if not str(materia).strip():
            raise ValueError("Indica la materia o l'area della sessione.")
        self.vault.registra("sessione", quando=quando, materia=str(materia).strip(),
                            argomento=str(fatto)[:300], minuti=minuti, note=str(note)[:500],
                            prossimo=str(prossimo_passo)[:300])
        return {"ok": True, "riprendi_da": prossimo_passo}

    def riprendi(self, eventi=None) -> list:
        """Per ogni materia, l'ultimo 'riprendi da qui' lasciato alla chiusura di una sessione."""
        ultimi = {}
        for e in (self.vault.eventi() if eventi is None else eventi):
            if e["tipo"] == "sessione" and e.get("prossimo"):
                ultimi[slug(e.get("materia", ""))] = {"materia": e.get("materia", ""), "quando": e["t"],
                                                      "fatto": e.get("argomento", ""),
                                                      "prossimo_passo": e["prossimo"]}
        return sorted(ultimi.values(), key=lambda x: x["quando"], reverse=True)

    def oggi(self, oggi=None) -> dict:
        """Il punto della situazione in poche righe: da chiamare all'inizio di ogni sessione."""
        oggi = oggi or date.today().isoformat()
        p = self.panoramica(oggi)
        lacune = self.lacune(oggi=oggi)["lacune"]
        return {
            "oggi": oggi,
            "riprendi_da_qui": self.riprendi()[:3],
            "da_ripassare": [{"id": x["id"], "titolo": x["titolo"], "materia": x["materia"],
                              "padronanza": x["padronanza"]} for x in self.ripassi(oggi=oggi, massimo=8)],
            "da_ripassare_totale": p["da_ripassare_oggi"],
            "lacune_da_cui_partire": [{"id": v["id"], "titolo": v["titolo"], "materia": v["materia"],
                                       "sblocca": len(v["blocca"])} for v in lacune if v["radice"]][:3],
            "esami": sorted((m["esame"] for m in p["materie"] if m["esame"] and m["esame"]["giorni"] >= 0),
                            key=lambda e: e["giorni"]),
            "inbox_da_smistare": p["da_smistare"],
            "bozze_da_confermare": self.bozze(),
            "manutenzione_proposte": self.manutenzione(oggi)["totale"],
            "giorni_di_fila": p["giorni_di_fila"],
            "materie": [{"nome": m["nome"], "note": m["concetti"], "padronanza_media": m["padronanza_media"]}
                        for m in p["materie"]],
            "cosa_so_di_te": self.vault.profilo()[-1500:],
            "come_usarlo": "Apri la sessione con 2-3 righe: da dove si riparte, cosa scade oggi, "
                           "eventuale inbox da smistare. Non elencare tutto.",
        }

    def manutenzione(self, oggi=None) -> dict:
        """Il 'sonno' del cervello: trova cosa va riordinato e lo PROPONE. Non modifica nulla."""
        oggi = oggi or date.today().isoformat()
        concetti = self.vault.concetti()
        eventi = self.vault.eventi()
        stati = self.stati(concetti, eventi)
        vettori, _ = self._vettori(concetti)
        proposte = []

        def proponi(tipo, titolo, perche, cosa_fare, ids):
            proposte.append({"tipo": tipo, "titolo": titolo, "perche": perche,
                             "cosa_fare": cosa_fare, "note": ids})

        ids = sorted(concetti)
        indice = {}                                      # parola -> note precedenti che la usano
        simili = {}
        for b in ids:
            punti = {}
            for p, x in vettori[b].items():
                voci = indice.setdefault(p, [])
                for a, y in voci:
                    punti[a] = punti.get(a, 0.0) + x * y
                voci.append((b, x))
            for a, s in punti.items():
                if s >= 0.62:
                    simili.setdefault(a, []).append((b, s))
        for a in ids:                                    # possibili doppioni
            for b, somiglianza in simili.get(a, ()):
                if somiglianza >= 0.62:
                    proponi("doppione", "%s ↔ %s" % (concetti[a]["titolo"], concetti[b]["titolo"]),
                            "Le due note si somigliano molto (%.0f%%)." % (somiglianza * 100),
                            "Fondile in una sola, oppure collegale se sono davvero due idee diverse.", [a, b])
        for cid, c in concetti.items():                  # riferimenti che non portano a nulla
            rotti = [p for p in c.get("prerequisiti", []) if p not in concetti]
            rotti += [l["a"] for l in c.get("collegamenti", []) if l["a"] not in concetti]
            if rotti:
                proponi("riferimento-rotto", c["titolo"],
                        "Rimanda a note che non esistono: " + ", ".join(rotti) + ".",
                        "Crea la nota mancante o togli il rimando.", [cid])
        collegati = set()
        for a in self.archi(concetti):
            collegati.update((a["da"], a["a"]))
        isolate = [cid for cid in ids if cid not in collegati]
        if len(concetti) >= 5:
            for cid in isolate[:8]:
                proponi("isolata", concetti[cid]["titolo"], "Non è collegata a nient'altro.",
                        "A cosa serve? Da cosa dipende? Un solo collegamento basta a renderla ritrovabile.", [cid])
        senza_fonte = [cid for cid in ids if concetti[cid].get("tipo") == "concetto"
                       and not concetti[cid].get("fonte")]
        if senza_fonte:
            proponi("senza-fonte", "%d concetti senza fonte" % len(senza_fonte),
                    "Senza fonte non puoi tornare a controllare, e il tutor non può usare il tuo materiale.",
                    "Indica lezione, slide o pagina.", senza_fonte[:12])
        errori = Counter((e.get("id"), e.get("errore")) for e in eventi
                         if e["tipo"] == "risposta" and e.get("errore") and e.get("id") in concetti)
        for (cid, errore), volte in errori.items():      # lo stesso errore, più volte
            if volte >= 2:
                proponi("errore-ricorrente", concetti[cid]["titolo"],
                        "Hai fatto %d volte lo stesso errore: %s" % (volte, errore),
                        "Probabile idea sbagliata di fondo. Scrivi una nota di tipo 'misconcezione' "
                        "(cosa pensavo, perché è sbagliato, cosa è giusto) e collegala al concetto.", [cid])
        vecchi = [v["file"] for v in self.vault.inbox() if v["quando"][:10] <= (
            date.fromisoformat(oggi) - timedelta(days=7)).isoformat()]
        if vecchi:
            proponi("inbox-ferma", "%d elementi fermi nella inbox da più di una settimana" % len(vecchi),
                    "Le catture non smistate non entrano nel cervello.",
                    "Smistale: diventano note, oppure si archiviano.", [])
        limite = (date.fromisoformat(oggi) - timedelta(days=10)).isoformat()
        mai = [cid for cid in ids if stati[cid]["padronanza"] is None and stati[cid]["prossimo"] != MAI
               and (concetti[cid].get("creato") or oggi)[:10] <= limite]
        if mai:
            proponi("mai-verificati", "%d concetti mai verificati da oltre 10 giorni" % len(mai),
                    "Finché non rispondi a una domanda, non si sa se li sai.",
                    "Fatti interrogare su questi.", mai[:12])
        return {"proposte": proposte, "totale": len(proposte),
                "regola": "Sono proposte. Non applicarne nessuna senza il sì dello studente, una alla volta."}

    # ------------------------------------------------------------- dashboard
    def dati_dashboard(self, oggi=None) -> dict:
        oggi = oggi or date.today().isoformat()
        concetti = self.vault.concetti()
        eventi = self.vault.eventi()
        stati = self.stati(concetti, eventi)
        archi = self.archi(concetti)
        nodi = []
        for cid, c in concetti.items():
            s = stati[cid]
            nodi.append({"id": cid, "titolo": c["titolo"], "materia": c["materia"],
                         "fonte": c.get("fonte", ""), "tag": c.get("tag", []),
                         "testo": c.get("testo", ""), "creato": c.get("creato", ""),
                         "file": c.get("file", ""), "tipo": c.get("tipo", "concetto"),
                         "padronanza": s["padronanza"],
                         "verifiche": s["verifiche"], "prossimo": s["prossimo"],
                         "da_ripassare": s["prossimo"] <= oggi, "errori": s["errori"],
                         "storia": s["storia"]})

        def titolo(k):
            return concetti[k]["titolo"] if k in concetti else k

        simulati = self.vault.eventi_simulati()
        storia = sorted(simulati + eventi, key=lambda e: e["t"])
        diario = []
        for e in sorted(simulati + eventi[-300:], key=lambda e: e["t"]):
            t = e["tipo"]
            if t == "sessione":
                testo = "Sessione di studio: %s" % e.get("materia", "")
                if e.get("argomento"):
                    testo += " · " + e["argomento"]
                if e.get("minuti"):
                    testo += " (%d min)" % e["minuti"]
            elif t == "risposta":
                testo = "Verifica: %s · voto %s/5" % (titolo(e.get("id")), e.get("voto"))
            elif t == "concetto":
                testo = "Nuovo concetto: %s" % titolo(e.get("id"))
            elif t == "collegamento":
                testo = "Nuovo collegamento: %s ↔ %s (%s)" % (titolo(e.get("da")), titolo(e.get("a")),
                                                              e.get("legame", ""))
            elif t == "esame":
                testo = "Esame fissato: %s il %s" % (e.get("materia", ""), e.get("data", ""))
            elif t == "cattura":
                testo = "Catturato nella inbox: %s" % e.get("titolo", "")
            elif t == "ricorda":
                testo = "Il cervello ha imparato qualcosa su di te"
            else:
                continue
            materia = e.get("materia") or concetti.get(e.get("id") or e.get("da"), {}).get("materia", "")
            diario.append({"t": e["t"], "tipo": t, "simulato": bool(e.get("simulato")), "testo": testo, "materia": materia,
                           "nota": e.get("errore") or e.get("note") or e.get("prossimo")
                                   or e.get("testo") or ""})
        attivita = Counter(e["t"][:10] for e in storia)
        minuti = sum(int(e.get("minuti") or 0) for e in storia if e["tipo"] == "sessione")
        return {
            "oggi": oggi,
            "panoramica": self.panoramica(oggi),
            "concetti": nodi,
            "archi": archi,
            "lacune": self.lacune(oggi=oggi),
            "ripassi": [s["id"] for s in self.ripassi(oggi=oggi, massimo=200)],
            "inbox": [{"file": v["file"], "quando": v["quando"],
                       "testo": (v["testo"] or "")[:600], "leggibile": v["testo"] is not None}
                      for v in self.vault.inbox()],
            "bozze": self.bozze(),
            "riprendi": self.riprendi(eventi),
            "profilo": self.vault.profilo(),
            "manutenzione": self.manutenzione(oggi),
            "storia": {"diario": diario, "simulati": len(simulati), "attivita": dict(attivita),
                       "andamento": self._andamento(concetti, storia, oggi),
                       "totali": {"verifiche": sum(1 for e in storia if e["tipo"] == "risposta"),
                                  "sessioni": sum(1 for e in storia if e["tipo"] == "sessione"),
                                  "minuti": minuti,
                                  "ponti": sum(1 for a in archi if a["ponte"])}},
        }

    def _andamento(self, concetti, eventi, oggi, massimo_giorni=367) -> list:
        """Per ogni giorno: quanti concetti c'erano e la padronanza media di quelli verificati."""
        if not eventi:
            return []
        fine = date.fromisoformat(oggi)
        inizio = max(_giorno(eventi[0]["t"]), fine - timedelta(days=massimo_giorni - 1))
        stati = {cid: _stato_vuoto() for cid in concetti}
        creati, i, serie = set(), 0, []
        g = inizio
        while g <= fine:
            limite = g.isoformat()
            while i < len(eventi) and eventi[i]["t"][:10] <= limite:
                e = eventi[i]
                if e["tipo"] == "concetto" and e.get("id") in concetti:
                    creati.add(e["id"])
                elif e["tipo"] == "risposta" and e.get("id") in stati:
                    creati.add(e["id"])
                    _applica_risposta(stati[e["id"]], e.get("voto", 0), e["t"])
                i += 1
            voti = [s["padronanza"] for s in stati.values() if s["padronanza"] is not None]
            serie.append({"giorno": limite, "concetti": len(creati),
                          "media": round(sum(voti) / len(voti), 2) if voti else None})
            g += timedelta(days=1)
        return serie

    # ------------------------------------------------- contesto per AI senza MCP
    def contesto(self, argomento="", oggi=None) -> str:
        from .regole import REGOLE_TUTOR
        oggi = oggi or date.today().isoformat()
        p = self.panoramica(oggi)
        righe = ["# Il mio second brain di studio (Sinapsi)", "",
                 "Sei il mio tutor. Qui sotto trovi le regole e un estratto della mia memoria di studio.",
                 "", REGOLE_TUTOR.strip(), "",
                 "Nota: in questa chat non puoi salvare nulla nel mio cervello. A fine sessione "
                 "scrivimi un riepilogo (concetti nuovi, voti 0-5, errori) che registrerò io.", "",
                 "## Situazione al %s" % oggi]
        for m in p["materie"]:
            media = "n.d." if m["padronanza_media"] is None else "%.1f/5" % m["padronanza_media"]
            esame = " · esame tra %d giorni" % m["esame"]["giorni"] if m["esame"] else ""
            righe.append("- %s: %d concetti, padronanza media %s%s" % (m["nome"], m["concetti"], media, esame))
        profilo = self.vault.profilo().strip()
        if profilo:
            righe += ["", "## Cosa sai già di me", profilo[-1200:]]
        for r in self.riprendi()[:3]:
            righe.append("- Riprendere %s da: %s" % (r["materia"], r["prossimo_passo"]))
        if argomento:
            righe += ["", "## Concetti collegati a: " + argomento]
            concetti = self.vault.concetti()
            for x in self.trova_collegati(argomento, massimo=6, oggi=oggi)["collegati"]:
                pad = "mai verificato" if x["padronanza"] is None else "padronanza %.1f/5" % x["padronanza"]
                righe += ["", "### %s (%s) · %s" % (x["titolo"], x["materia"], pad),
                          "Fonte: " + (x["fonte"] or "n.d."), concetti[x["id"]].get("testo", "")]
        lacune = self.lacune(oggi=oggi)["lacune"]
        if lacune:
            righe += ["", "## Le mie lacune (dalla più urgente)"]
            for v in lacune[:8]:
                cause = ", ".join(c["titolo"] for c in v["cause_probabili"])
                righe.append("- %s (%s), padronanza %.1f/5%s%s" % (
                    v["titolo"], v["materia"], v["padronanza"],
                    " · causa probabile: " + cause if cause else "",
                    " · errori: " + "; ".join(v["errori_tipici"]) if v["errori_tipici"] else ""))
        return "\n".join(righe) + "\n"
