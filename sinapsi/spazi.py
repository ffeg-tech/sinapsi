"""Spazi: più cervelli separati nella stessa cartella (università, personale, lavoro…).

Ogni spazio è una cartella autosufficiente. Uno spazio è 'aperto' oppure 'privato':
una sessione AI lavora su UN solo spazio e può leggere in più solo gli spazi aperti.
Uno spazio privato viene letto dall'AI soltanto se la colleghi tu a quello spazio.
"""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from .motore import Cervello
from .vault import _scrivi_atomico, slug

PROGETTO = Path(__file__).resolve().parent.parent
INIZIALI = {"universita": {"nome": "Università", "privato": False},
            "personale": {"nome": "Personale", "privato": True},
            "lavoro": {"nome": "Lavoro", "privato": True}}


def _senza_doppioni(coppie):
    """Una chiave ripetuta potrebbe riaprire uno spazio privato: meglio trattarla come errore."""
    d = dict(coppie)
    if len(d) != len(coppie):
        raise ValueError("chiave ripetuta")
    return d


class Casa:
    def __init__(self, radice):
        self.radice = Path(radice)
        self.file = self.radice / "spazi.json"
        self.radice.mkdir(parents=True, exist_ok=True)
        gia_usata = ((self.radice / "materie").is_dir() or any((self.radice / k).is_dir() for k in INIZIALI)
                     or any(d.is_dir() and (d / "materie").is_dir() for d in self.radice.iterdir()))
        self._migra()
        if not self.file.exists():           # registro sparito da un vault già usato: tutto privato
            self._salva(self._di_emergenza() if gia_usata else
                        {"predefinito": "universita", "spazi": {k: dict(v) for k, v in INIZIALI.items()}})
        for chiave in self.registro()["spazi"]:
            Cervello(self.radice / chiave)   # crea le cartelle che mancano
            self._proteggi(self.radice / chiave)
        self._proteggi(self.radice)

    def _proteggi(self, cartella):
        """Un .gitignore dentro i dati: Git li ignora ovunque stiano, anche se copiati.
        Se il vault è un repository Git per scelta della persona, non lo tocca."""
        f = cartella / ".gitignore"
        nel_programma = self.radice.resolve() == PROGETTO    # vault = cartella del programma
        if nel_programma and cartella == self.radice:
            return                                           # quel .gitignore è del programma
        if not f.exists() and (nel_programma or not (self.radice / ".git").exists()):
            f.write_text("# Dati personali di Sinapsi: non vanno pubblicati\n*\n", encoding="utf-8")

    def _di_emergenza(self) -> dict:
        """Registro illeggibile o mancante: nel dubbio ogni spazio è privato."""
        spazi = {k: {"nome": v["nome"], "privato": True} for k, v in INIZIALI.items()}
        for d in sorted(self.radice.iterdir()):
            if d.is_dir() and (d / "materie").is_dir() and slug(d.name) == d.name:
                spazi.setdefault(d.name, {"nome": d.name, "privato": True})
        return {"predefinito": "universita", "spazi": spazi}

    def _migra(self):
        """v0.1 teneva le note direttamente in vault/: le sposta nello spazio 'universita'."""
        if self.file.exists() or not (self.radice / "materie").is_dir():
            return
        destinazione = self.radice / "universita"
        destinazione.mkdir(exist_ok=True)
        for nome in ("materie", "esami", "diario.jsonl"):
            if (self.radice / nome).exists() and not (destinazione / nome).exists():
                os.replace(self.radice / nome, destinazione / nome)

    def _leggi(self):
        """Il registro su disco, oppure None se manca o non è valido."""
        try:
            r = json.loads(self.file.read_text(encoding="utf-8"), object_pairs_hook=_senza_doppioni)
            if (isinstance(r, dict) and isinstance(r.get("spazi"), dict) and r["spazi"]
                    and all(isinstance(v, dict) and slug(k) == k for k, v in r["spazi"].items())):
                if not isinstance(r.get("predefinito"), str) or r["predefinito"] not in r["spazi"]:
                    r["predefinito"] = sorted(r["spazi"])[0]
                return r
        except (OSError, ValueError, RecursionError):
            pass
        return None

    def registro(self) -> dict:
        return self._leggi() or self._di_emergenza()

    def _salva(self, registro):
        if self.file.exists() and self._leggi() is None:     # rovinato: tienine una copia
            n = 1
            while (self.radice / ("spazi-rovinato-%d.json" % n)).exists():
                n += 1
            shutil.copy2(self.file, self.radice / ("spazi-rovinato-%d.json" % n))
        _scrivi_atomico(self.file, json.dumps(registro, ensure_ascii=False, indent=2) + "\n")

    def elenco(self) -> list:
        r = self.registro()
        return [{"id": k, "nome": v.get("nome", k), "privato": v.get("privato") is not False,
                 "predefinito": k == r["predefinito"]} for k, v in sorted(r["spazi"].items())]

    def chiave(self, nome=None) -> str:
        r = self.registro()
        if not nome:
            return r["predefinito"]
        k = slug(nome)
        if k not in r["spazi"]:
            raise ValueError("Spazio sconosciuto: %s. Spazi disponibili: %s" % (nome, ", ".join(sorted(r["spazi"]))))
        return k

    def cervello(self, nome=None) -> Cervello:
        return Cervello(self.radice / self.chiave(nome))

    def crea(self, nome, privato=True) -> dict:
        nome = " ".join(str(nome).split())
        k = slug(nome)
        if not nome or k == "senza-nome":
            raise ValueError("Dai un nome allo spazio.")
        r = self.registro()
        if k in r["spazi"]:
            raise ValueError("Esiste già uno spazio con questo nome.")
        r["spazi"][k] = {"nome": nome, "privato": bool(privato)}
        self._salva(r)
        Cervello(self.radice / k)
        self._proteggi(self.radice / k)
        return {"id": k, "nome": nome, "privato": bool(privato)}

    def imposta_privato(self, nome, privato) -> dict:
        r = self.registro()
        k = self.chiave(nome)
        r["spazi"][k]["privato"] = bool(privato)
        self._salva(r)
        return {"id": k, "privato": bool(privato)}

    def leggibili_da(self, nome) -> list:
        """Gli ALTRI spazi che una sessione aperta su 'nome' può leggere: solo quelli aperti."""
        qui = self.chiave(nome)
        return [s for s in self.elenco() if s["id"] != qui and not s["privato"]]
