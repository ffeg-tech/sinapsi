"""Spazi: più cervelli separati nella stessa cartella (università, personale, lavoro…).

Ogni spazio è una cartella autosufficiente. Uno spazio è 'aperto' oppure 'privato':
una sessione AI lavora su UN solo spazio e può leggere in più solo gli spazi aperti.
Uno spazio privato viene letto dall'AI soltanto se la colleghi tu a quello spazio.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from .motore import Cervello
from .vault import _scrivi_atomico, slug

INIZIALI = {"universita": {"nome": "Università", "privato": False},
            "personale": {"nome": "Personale", "privato": True},
            "lavoro": {"nome": "Lavoro", "privato": True}}


class Casa:
    def __init__(self, radice):
        self.radice = Path(radice)
        self.file = self.radice / "spazi.json"
        self.radice.mkdir(parents=True, exist_ok=True)
        self._migra()
        if not self.file.exists():
            self._salva({"predefinito": "universita", "spazi": dict(INIZIALI)})
        for chiave in self.registro()["spazi"]:
            Cervello(self.radice / chiave)   # crea le cartelle che mancano

    def _migra(self):
        """v0.1 teneva le note direttamente in vault/: le sposta nello spazio 'universita'."""
        if self.file.exists() or not (self.radice / "materie").is_dir():
            return
        destinazione = self.radice / "universita"
        destinazione.mkdir(exist_ok=True)
        for nome in ("materie", "esami", "diario.jsonl"):
            if (self.radice / nome).exists() and not (destinazione / nome).exists():
                os.replace(self.radice / nome, destinazione / nome)

    def registro(self) -> dict:
        try:
            r = json.loads(self.file.read_text(encoding="utf-8"))
            if isinstance(r.get("spazi"), dict) and r["spazi"]:
                if r.get("predefinito") not in r["spazi"]:
                    r["predefinito"] = sorted(r["spazi"])[0]
                return r
        except (OSError, ValueError):
            pass
        return {"predefinito": "universita", "spazi": dict(INIZIALI)}

    def _salva(self, registro):
        _scrivi_atomico(self.file, json.dumps(registro, ensure_ascii=False, indent=2) + "\n")

    def elenco(self) -> list:
        r = self.registro()
        return [{"id": k, "nome": v.get("nome", k), "privato": bool(v.get("privato")),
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
