"""Test di Sinapsi. Esegui con:  python -m unittest discover -s tests -v"""
import json
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADICE))

from sinapsi import web                                   # noqa: E402
from sinapsi.demo import crea_demo                        # noqa: E402
from sinapsi.motore import Cervello, parole               # noqa: E402
from sinapsi.vault import leggi_nota, scrivi_nota, slug   # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.c = Cervello(Path(self._tmp.name) / "vault")

    def tearDown(self):
        self._tmp.cleanup()


class TestBozze(Base):
    def test_non_contano_finche_non_confermate(self):
        self.c.in_bozza("aggiungi_nota", {"titolo": "Flusso", "materia": "Fisica"})
        self.c.in_bozza("registra_risposta", {"concetto": "Flusso", "voto": 4})
        self.c.in_bozza("ricorda", {"testo": "Preferisce esempi"})
        self.assertEqual(self.c.vault.concetti(), {})
        self.assertEqual(self.c.vault.eventi(), [])
        self.assertEqual(self.c.vault.profilo(), "")
        self.assertEqual(len(self.c.dati_dashboard()["bozze"]), 3)
        r = self.c.conferma_bozze()
        self.assertEqual((len(r["confermate"]), r["ancora_in_bozza"]), (3, []))
        self.assertEqual(self.c.stati()["flusso"]["padronanza"], 4.0)
        self.assertEqual(self.c.conferma_bozze()["confermate"], [])

    def test_scarta_tranne_ed_errore(self):
        a = self.c.in_bozza("aggiungi_nota", {"titolo": "A", "materia": "X"})["bozza"]
        b = self.c.in_bozza("registra_risposta", {"concetto": "A", "voto": 3})["bozza"]
        self.assertEqual(len(self.c.conferma_bozze(tranne=[a, b])["ancora_in_bozza"]), 2)
        self.c.scarta_bozze([a])
        self.assertTrue((self.c.vault.dir_bozze / "scartate" / (a + ".json")).exists())
        r = self.c.conferma_bozze()
        self.assertEqual(len(r["non_riuscite"]), 1)
        self.assertIn("non trovato", r["ancora_in_bozza"][0]["problema"])

    def test_chiudi_mcp_conferma(self):
        from sinapsi.mcp_server import esegui
        esegui(self.c, "aggiungi_nota", {"titolo": "A", "materia": "X"})
        self.assertNotIn("a", self.c.vault.concetti())
        r = esegui(self.c, "chiudi", {"materia": "X"})
        self.assertEqual(len(r["bozze"]["confermate"]), 1)
        self.assertIn("a", self.c.vault.concetti())


class TestVault(Base):
    def test_slug(self):
        self.assertEqual(slug("Velocità e accelerazione!"), "velocita-e-accelerazione")
        self.assertEqual(slug("   "), "senza-nome")

    def test_nota_andata_e_ritorno(self):
        c = {"id": "faraday", "titolo": "Legge di Faraday: induzione", "materia": "Fisica 2",
             "fonte": "Lezione 7, slide 12", "tag": ["induzione"], "prerequisiti": ["flusso"],
             "collegamenti": [{"tipo": "analogia", "a": "ampere"}], "creato": "2026-10-01T10:00:00",
             "testo": "f.e.m. = -dΦ/dt\n\n---\nseconda parte"}
        letto = leggi_nota(scrivi_nota(c))
        for k in ("titolo", "materia", "fonte", "tag", "prerequisiti", "collegamenti", "testo"):
            self.assertEqual(letto[k], c[k], k)

    def test_nota_scritta_a_mano_senza_frontmatter(self):
        cartella = self.c.vault.dir_materie / "chimica"
        cartella.mkdir(parents=True)
        (cartella / "mole.md").write_text("La mole è una quantità di sostanza.", encoding="utf-8")
        c = self.c.vault.concetti()["mole"]
        self.assertEqual(c["materia"], "Chimica")
        self.assertIn("quantità", c["testo"])
        self.assertEqual(len(self.c.dati_dashboard()["concetti"]), 1)

    def test_diario_con_riga_rovinata(self):
        self.c.registra_sessione("Fisica", "prova", 30)
        with open(self.c.vault.file_diario, "a", encoding="utf-8") as f:
            f.write("{questa non è json\n")
        self.c.registra_sessione("Fisica", "prova 2", 30)
        self.assertEqual(len(self.c.vault.eventi()), 2)

    def test_titolo_su_piu_righe_non_rompe_la_nota(self):
        self.c.aggiungi_concetto("Titolo\nmateria: Hack", "Fisica", "testo")
        c = list(self.c.vault.concetti().values())[0]
        self.assertEqual(c["materia"], "Fisica")


class TestMotore(Base):
    def test_aggiungi_e_aggiorna(self):
        r = self.c.aggiungi_concetto("Derivata", "Analisi 1", "pendenza della tangente", "Lez. 9")
        self.assertTrue(r["nuovo"])
        r = self.c.aggiungi_concetto("derivata", "Analisi 1", "limite del rapporto incrementale")
        self.assertFalse(r["nuovo"])
        concetti = self.c.vault.concetti()
        self.assertEqual(len(concetti), 1)
        self.assertEqual(concetti["derivata"]["fonte"], "Lez. 9")   # la fonte non si perde

    def test_stesso_titolo_in_due_materie(self):
        self.c.aggiungi_concetto("Lavoro", "Fisica 1")
        r = self.c.aggiungi_concetto("Lavoro", "Economia")
        self.assertEqual(len(self.c.vault.concetti()), 2)
        self.assertNotEqual(r["id"], "lavoro")

    def test_prerequisito_inesistente_viene_segnalato(self):
        r = self.c.aggiungi_concetto("Derivata", "Analisi 1", prerequisiti=["Limite"])
        self.assertEqual(r["riferimenti_non_trovati"], ["Limite"])

    def test_niente_cicli_di_prerequisiti(self):
        self.c.aggiungi_concetto("A", "M")
        self.c.aggiungi_concetto("B", "M", prerequisiti=["A"])
        self.c.aggiungi_concetto("C", "M", prerequisiti=["B"])
        with self.assertRaises(ValueError):
            self.c.collega("C", "A", "prerequisito")
        r = self.c.aggiungi_concetto("A", "M", prerequisiti=["C"])
        self.assertTrue(r["riferimenti_non_trovati"])
        self.assertEqual(self.c.vault.concetti()["a"]["prerequisiti"], [])
        self.c.lacune()   # non deve andare in loop

    def test_ripetizione_spaziata(self):
        self.c.aggiungi_concetto("Limite", "Analisi 1", quando="2026-10-01T10:00:00")
        self.assertEqual(self.c.stati()["limite"]["prossimo"], "2026-10-02")
        self.c.registra_risposta("Limite", 4, quando="2026-10-02T10:00:00")
        self.assertEqual(self.c.stati()["limite"]["prossimo"], "2026-10-03")
        self.c.registra_risposta("Limite", 4, quando="2026-10-03T10:00:00")
        self.assertEqual(self.c.stati()["limite"]["prossimo"], "2026-10-07")
        self.c.registra_risposta("Limite", 5, quando="2026-10-07T10:00:00")
        s = self.c.stati()["limite"]
        self.assertGreaterEqual(s["intervallo"], 9)
        self.c.registra_risposta("Limite", 1, "d", "errore x", quando="2026-10-20T10:00:00")
        s = self.c.stati()["limite"]
        self.assertEqual(s["prossimo"], "2026-10-21")     # sbagliato: si riparte da domani
        self.assertEqual(s["errori"], ["errore x"])
        self.assertLess(s["padronanza"], 4)

    def test_voto_non_valido(self):
        self.c.aggiungi_concetto("Limite", "Analisi 1")
        for voto in (6, -1, "abc", None):
            with self.assertRaises(ValueError):
                self.c.registra_risposta("Limite", voto)
        with self.assertRaises(ValueError):
            self.c.registra_risposta("Non esiste", 3)

    def test_lacune_risalgono_ai_prerequisiti(self):
        self.c.aggiungi_concetto("Flusso", "Fisica 2")
        self.c.aggiungi_concetto("Faraday", "Fisica 2", prerequisiti=["Flusso"])
        self.c.aggiungi_concetto("RLC", "Fisica 2", prerequisiti=["Faraday"])
        self.c.registra_risposta("Flusso", 1)
        self.c.registra_risposta("Faraday", 2)
        voci = self.c.lacune()["lacune"]
        self.assertEqual([v["id"] for v in voci], ["flusso", "faraday"])
        self.assertTrue(voci[0]["radice"])
        self.assertEqual({b["id"] for b in voci[0]["blocca"]}, {"faraday", "rlc"})
        self.assertEqual(voci[1]["cause_probabili"][0]["id"], "flusso")
        self.assertEqual(self.c.lacune()["mai_verificati"], 1)

    def test_collegati_privilegia_le_altre_materie(self):
        self.c.aggiungi_concetto("Prodotto vettoriale", "Algebra", "vettore perpendicolare, mano destra")
        self.c.aggiungi_concetto("Momento angolare", "Fisica 1", "L = r × p prodotto vettoriale",
                                 prerequisiti=["Prodotto vettoriale"])
        self.c.aggiungi_concetto("Forza di Lorentz", "Fisica 2", "F = q v × B, prodotto vettoriale tra velocità e campo")
        r = self.c.trova_collegati("sto studiando la forza su una carica: prodotto vettoriale v × B", "Fisica 2")
        titoli = [x["titolo"] for x in r["collegati"]]
        self.assertIn("Prodotto vettoriale", titoli)
        self.assertTrue(all(x["stato"] == "suggerito" for x in r["collegati"]))
        r = self.c.trova_collegati("Momento angolare")
        primo = r["collegati"][0]
        self.assertEqual((primo["titolo"], primo["tipo"], primo["stato"]), ("Prodotto vettoriale", "prerequisito", "confermato"))
        self.assertTrue(primo["ripassa_prima"])

    def test_collega_tra_materie(self):
        self.c.aggiungi_concetto("Oscillatore", "Fisica 1")
        self.c.aggiungi_concetto("RLC", "Fisica 2")
        r = self.c.collega("RLC", "Oscillatore", "analogia")
        self.assertTrue(r["tra_materie"])
        self.c.collega("Oscillatore", "RLC", "analogia")   # doppione nell'altro verso: ignorato
        self.assertEqual(len(self.c.archi(self.c.vault.concetti())), 1)

    def test_cervello_vuoto(self):
        self.assertEqual(self.c.panoramica()["concetti"], 0)
        self.assertEqual(self.c.trova_collegati("qualcosa")["collegati"], [])
        self.assertEqual(self.c.ripassi(), [])
        d = self.c.dati_dashboard()
        self.assertEqual(d["storia"]["andamento"], [])
        self.assertIn("Regole del tutor", self.c.contesto("x"))

    def test_esame(self):
        self.c.aggiungi_concetto("Gauss", "Fisica 2")
        with self.assertRaises(ValueError):
            self.c.imposta_esame("Fisica 2", "domani")
        oggi = date.today()
        self.c.imposta_esame("Fisica 2", (oggi + timedelta(days=10)).isoformat())
        self.c.aggiungi_materiale_esame("Fisica 2", "Appello 1", "Enuncia Gauss")
        p = self.c.prepara_esame("fisica 2")
        self.assertEqual(p["esame"]["giorni"], 10)
        self.assertEqual(len(p["materiale_esame"]), 1)

    def test_parole(self):
        self.assertEqual(parole("i vettori e il vettore"), ["vettor", "vettor"])

    def test_serie_di_giorni(self):
        oggi = date(2026, 12, 3)
        for g in (1, 2, 3):
            self.c.registra_sessione("M", quando="2026-12-0%dT10:00:00" % g)
        self.assertEqual(self.c.panoramica(oggi.isoformat())["giorni_di_fila"], 3)
        self.assertEqual(self.c.panoramica("2026-12-04")["giorni_di_fila"], 3)   # oggi non ancora
        self.assertEqual(self.c.panoramica("2026-12-06")["giorni_di_fila"], 0)


class TestCervelloAttivo(Base):
    def test_note_libere_non_si_ripassano(self):
        self.c.aggiungi_concetto("Obiettivi", "Personale", "laurearmi", tipo="nota", quando="2026-01-01T10:00:00")
        self.c.aggiungi_concetto("Limite", "Analisi 1", quando="2026-01-01T10:00:00")
        self.assertEqual([x["id"] for x in self.c.ripassi()], ["limite"])
        self.assertEqual(self.c.lacune()["mai_verificati"], 1)
        self.assertIsNone(self.c.leggi_concetto("Obiettivi")["prossimo_ripasso"])
        with self.assertRaises(ValueError):
            self.c.aggiungi_concetto("X", "Y", tipo="inventato")
        self.c.aggiungi_concetto("Obiettivi", "Personale", "laurearmi presto")   # aggiornare non cambia il tipo
        self.assertEqual(self.c.vault.concetti()["obiettivi"]["tipo"], "nota")

    def test_cattura_e_archivio(self):
        r = self.c.cattura("Il prof chiede sempre Gauss all'orale", quando="2026-11-01T10:00:00")
        self.c.cattura("Il prof chiede sempre Gauss all'orale", quando="2026-11-01T10:00:00")   # stesso istante
        voci = self.c.vault.inbox()
        self.assertEqual(len(voci), 2)
        self.assertEqual(voci[0]["quando"], "2026-11-01T10:00:00")
        (self.c.vault.dir_inbox / "foto.jpg").write_bytes(b"\xff\xd8")     # file trascinato a mano
        self.assertIsNone([v for v in self.c.vault.inbox() if v["file"] == "foto.jpg"][0]["testo"])
        dove = self.c.archivia_cattura(r["file"])["spostato_in"]
        self.assertTrue((self.c.vault.radice / dove).exists())              # spostato, non cancellato
        self.assertEqual(len(self.c.vault.inbox()), 2)
        for cattivo in ("../diario.jsonl", "/etc/passwd", "", "non-esiste.md"):
            with self.assertRaises(ValueError):
                self.c.archivia_cattura(cattivo)
        self.assertTrue(self.c.vault.file_diario.exists())
        with self.assertRaises(ValueError):
            self.c.cattura("   ")

    def test_chiudi_e_oggi(self):
        self.c.chiudi("Fisica 2", "flusso", "esercizi sul flusso", 40, quando="2026-12-01T18:00:00")
        self.c.chiudi("Fisica 2", "Gauss", "passare a Faraday", 40, quando="2026-12-02T18:00:00")
        self.c.chiudi("Analisi 1", "limiti", "", 30, quando="2026-12-02T19:00:00")   # senza prossimo passo
        self.c.ricorda("Capisce meglio dagli esempi", quando="2026-12-02T20:00:00")
        o = self.c.oggi("2026-12-03")
        self.assertEqual([r["prossimo_passo"] for r in o["riprendi_da_qui"]], ["passare a Faraday"])
        self.assertIn("esempi", o["cosa_so_di_te"])
        self.assertIn("detto da te", o["cosa_so_di_te"])
        self.assertEqual(o["giorni_di_fila"], 2)
        with self.assertRaises(ValueError):
            self.c.chiudi("  ")

    def test_manutenzione_propone_senza_modificare(self):
        for t in ("Uno", "Due", "Tre", "Quattro"):
            self.c.aggiungi_concetto(t, "M", "testo diverso " + t, "fonte")
        self.c.aggiungi_concetto("Derivata", "Analisi", "limite del rapporto incrementale di una funzione")
        self.c.aggiungi_concetto("Derivata prima", "Analisi 2", "limite del rapporto incrementale di una funzione")
        self.c.collega("Uno", "Due")
        for _ in range(2):
            self.c.registra_risposta("Uno", 1, errore="segno sbagliato")
        self.c.cattura("vecchia", quando="2026-01-01T10:00:00")
        prima = sorted(p.read_text(encoding="utf-8") for p in self.c.vault.dir_materie.glob("*/*.md"))
        tipi = {x["tipo"] for x in self.c.manutenzione()["proposte"]}
        self.assertTrue({"doppione", "isolata", "senza-fonte", "errore-ricorrente", "inbox-ferma"} <= tipi, tipi)
        dopo = sorted(p.read_text(encoding="utf-8") for p in self.c.vault.dir_materie.glob("*/*.md"))
        self.assertEqual(prima, dopo)
        # una nota modificata a mano con un rimando inesistente
        f = next(self.c.vault.dir_materie.glob("*/tre.md"))
        f.write_text(f.read_text(encoding="utf-8").replace("prerequisiti: []", "prerequisiti: [fantasma]"), encoding="utf-8")
        self.assertIn("riferimento-rotto", {x["tipo"] for x in self.c.manutenzione()["proposte"]})
        self.c.dati_dashboard()

    def test_wikilink_per_obsidian(self):
        self.c.aggiungi_concetto("Limite", "Analisi 1", "testo del limite")
        self.c.aggiungi_concetto("Derivata", "Analisi 1", "testo", prerequisiti=["Limite"])
        grezzo = next(self.c.vault.dir_materie.glob("*/derivata.md")).read_text(encoding="utf-8")
        self.assertIn("[[limite]]", grezzo)
        self.c.aggiungi_concetto("Derivata", "Analisi 1", "testo nuovo")      # riscrittura: nessun accumulo
        grezzo = next(self.c.vault.dir_materie.glob("*/derivata.md")).read_text(encoding="utf-8")
        self.assertEqual(grezzo.count("[[limite]]"), 1)
        self.assertEqual(self.c.vault.concetti()["derivata"]["testo"], "testo nuovo")


class TestSpazi(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.radice = Path(self._tmp.name) / "vault"

    def tearDown(self):
        self._tmp.cleanup()

    def test_spazi_separati(self):
        from sinapsi.spazi import Casa
        casa = Casa(self.radice)
        self.assertEqual([(s["id"], s["privato"]) for s in casa.elenco()], [("lavoro", True), ("personale", True), ("universita", False)])
        casa.cervello("personale").aggiungi_concetto("Segreto", "Diario", "cosa privata", tipo="diario")
        casa.cervello().aggiungi_concetto("Limite", "Analisi 1")
        self.assertEqual(list(casa.cervello("universita").vault.concetti()), ["limite"])
        self.assertEqual([s["id"] for s in casa.leggibili_da("personale")], ["universita"])
        self.assertEqual(casa.leggibili_da("universita"), [])              # il privato non è leggibile da fuori
        casa.crea("Tesi", privato=False)
        self.assertEqual([s["id"] for s in casa.leggibili_da("universita")], ["tesi"])
        for cattivo in ("", "Tesi", "../fuori"):
            with self.assertRaises(ValueError):
                casa.crea(cattivo) if cattivo != "../fuori" else casa.cervello(cattivo)
        self.assertEqual(Casa(self.radice).chiave(), "universita")         # riaprendo, il registro resta

    def test_migrazione_dalla_versione_precedente(self):
        from sinapsi.spazi import Casa
        vecchio = Cervello(self.radice)                                    # layout v0.1: note direttamente in vault/
        vecchio.aggiungi_concetto("Limite", "Analisi 1")
        vecchio.registra_risposta("Limite", 4)
        import shutil
        for extra in ("inbox", "fonti"):
            shutil.rmtree(self.radice / extra)
        casa = Casa(self.radice)
        c = casa.cervello("universita")
        self.assertEqual(list(c.vault.concetti()), ["limite"])
        self.assertEqual(c.stati()["limite"]["padronanza"], 4.0)
        self.assertFalse((self.radice / "materie").exists())

    def test_registro_rovinato(self):
        from sinapsi.spazi import Casa
        Casa(self.radice)
        (self.radice / "spazi.json").write_text("{rotto", encoding="utf-8")
        self.assertEqual(Casa(self.radice).chiave(), "universita")

    def test_registro_rovinato_diventa_privato(self):
        from sinapsi.spazi import Casa
        casa = Casa(self.radice)
        casa.crea("Tesi", privato=False)
        for rotto in ("{rotto", "[]", '{"spazi": {"universita": 1}}', '{"spazi": {"universita": {}}}'):
            (self.radice / "spazi.json").write_text(rotto, encoding="utf-8")
            self.assertTrue(all(s["privato"] for s in Casa(self.radice).elenco()), rotto)
        (self.radice / "spazi.json").unlink()
        elenco = Casa(self.radice).elenco()
        self.assertIn("tesi", [s["id"] for s in elenco])
        self.assertTrue(all(s["privato"] for s in elenco))

    def test_dati_ignorati_da_git(self):
        from sinapsi.spazi import Casa
        Casa(self.radice)
        for d in (self.radice, self.radice / "universita"):
            self.assertIn("*", (d / ".gitignore").read_text(encoding="utf-8").splitlines())

    def test_spazio_nuovo_protetto_subito(self):
        from sinapsi.spazi import Casa
        Casa(self.radice).crea("Tesi")
        self.assertTrue((self.radice / "tesi" / ".gitignore").exists())

    def test_vault_nella_cartella_del_programma(self):
        from sinapsi import spazi
        from unittest import mock
        (self.radice / ".git").mkdir(parents=True)
        with mock.patch.object(spazi, "PROGETTO", self.radice.resolve()):
            spazi.Casa(self.radice).crea("Tesi")
        self.assertTrue((self.radice / "tesi" / ".gitignore").exists())
        self.assertFalse((self.radice / ".gitignore").exists())

    def test_registro_mancante_con_soli_spazi_creati(self):
        from sinapsi.spazi import Casa
        for cartella in ("tesi/materie", "materie"):
            radice = self.radice / ("caso-" + cartella.split("/")[0])
            (radice / cartella).mkdir(parents=True)
            elenco = Casa(radice).elenco()
            self.assertTrue(all(s["privato"] for s in elenco), cartella)
        self.assertIn("tesi", [s["id"] for s in Casa(self.radice / "caso-tesi").elenco()])

    def test_registri_strani(self):
        from sinapsi.spazi import Casa
        Casa(self.radice)
        f = self.radice / "spazi.json"
        f.write_text('{"predefinito": [], "spazi": {"universita": {"privato": true}}}', encoding="utf-8")
        self.assertEqual(Casa(self.radice).chiave(), "universita")
        for rotto in ("[" * 100000, '{"spazi": {"../fuori": {"privato": false}}}',
                      '{"spazi": {"universita": {"privato": true}, "universita": {"privato": false}}}'):
            f.write_text(rotto, encoding="utf-8")
            self.assertTrue(all(s["privato"] for s in Casa(self.radice).elenco()), rotto[:60])
        self.assertFalse((self.radice.parent / "fuori").exists())
        Casa(self.radice).crea("Tesi")
        self.assertEqual((self.radice / "spazi-rovinato-1.json").read_text(encoding="utf-8"), rotto)

    def test_inbox_percorso_solo_per_file_non_testuali(self):
        from sinapsi.spazi import Casa
        c = Casa(self.radice).cervello("universita")
        c.cattura("ciao")
        (c.vault.dir_inbox / "foto.jpg").write_bytes(b"x")
        voci = {v["file"].split(".")[-1]: v for v in c.vault.inbox()}
        self.assertNotIn("percorso", voci["md"])
        self.assertIn("percorso", voci["jpg"])

    def test_export_nasconde_nome_cattura(self):
        from sinapsi.spazi import Casa
        casa = Casa(self.radice)
        c = casa.cervello("universita")
        f = c.cattura("xsegretissima")["file"]
        c.aggiungi_concetto("Nota", "Analisi 1", fonte=c.archivia_cattura(f)["spostato_in"])
        c.aggiungi_concetto("Altra", "Analisi 1", fonte="Dispensa cap. 3")
        html = web.esporta(casa, Path(self._tmp.name) / "m.html").read_text(encoding="utf-8")
        self.assertNotIn("xsegretissima", html)
        self.assertIn("Dispensa cap. 3", html)

    def test_vault_gia_repository_non_toccato(self):
        from sinapsi.spazi import Casa
        (self.radice / ".git").mkdir(parents=True)
        Casa(self.radice)
        self.assertFalse((self.radice / ".gitignore").exists())
        self.assertFalse((self.radice / "universita" / ".gitignore").exists())

    def test_export_solo_mappa(self):
        from sinapsi.spazi import Casa
        casa = Casa(self.radice)
        c = casa.cervello("universita")
        c.aggiungi_concetto("Limite", "Analisi 1")
        c.cattura("XCATTURA")
        c.ricorda("XPROFILO")
        c.in_bozza("ricorda", {"testo": "XBOZZA"})
        c.registra_risposta("Limite", 1, "XDOMANDA", "XERRORE")
        c.chiudi("Analisi 1", "XFATTO", "XPASSO", 30)
        html = web.esporta(casa, Path(self._tmp.name) / "m.html", solo="Universita").read_text(encoding="utf-8")
        self.assertIn("Limite", html)
        for x in ("CATTURA", "PROFILO", "BOZZA", "DOMANDA", "ERRORE", "FATTO", "PASSO"):
            self.assertNotIn("X" + x, html)

    def test_errore_di_file_senza_percorso(self):
        from sinapsi.spazi import Casa
        c = Casa(self.radice).cervello("universita")
        (c.vault.dir_materie / "zz").write_text("x", encoding="utf-8")
        c.in_bozza("aggiungi_nota", {"titolo": "A", "materia": "zz"})
        r = c.conferma_bozze()
        self.assertEqual(len(r["non_riuscite"]), 1)
        self.assertNotIn(Path(self._tmp.name).name, json.dumps(r))

    def test_export_esclude_i_privati(self):
        from sinapsi.spazi import Casa
        casa = Casa(self.radice)
        casa.cervello("personale").aggiungi_concetto("Segretissimo", "Diario", tipo="diario")
        casa.cervello("universita").aggiungi_concetto("Limite", "Analisi 1")
        html = web.esporta(casa, Path(self._tmp.name) / "m.html").read_text(encoding="utf-8")
        self.assertIn("Limite", html)
        self.assertNotIn("Segretissimo", html)
        self.assertNotIn(str(RADICE), html)                                # nessun percorso del computer
        html = web.esporta(casa, Path(self._tmp.name) / "p.html", solo="personale").read_text(encoding="utf-8")
        self.assertIn("Segretissimo", html)

    def test_collega_app_desktop(self):
        from sinapsi.__main__ import collega_claude_desktop
        cfg = Path(self._tmp.name) / "Claude" / "claude_desktop_config.json"
        blocco = web.configurazione_mcp("universita")
        with self.assertRaises(ValueError):
            collega_claude_desktop(blocco, cfg)                            # app mai installata
        cfg.parent.mkdir()
        cfg.write_text(json.dumps({"mcpServers": {"altro": {"command": "x"}}, "tema": "scuro"}), encoding="utf-8")
        collega_claude_desktop(blocco, cfg)
        collega_claude_desktop(web.configurazione_mcp("personale"), cfg)
        r = json.loads(cfg.read_text(encoding="utf-8"))
        self.assertEqual(set(r["mcpServers"]), {"altro", "sinapsi-universita", "sinapsi-personale"})
        self.assertEqual(r["tema"], "scuro")
        self.assertEqual(r["mcpServers"]["sinapsi-universita"]["args"][-2:], ["--spazio", "universita"])
        self.assertTrue(cfg.with_name(cfg.name + ".bak").exists())
        cfg.write_text("{non valido", encoding="utf-8")
        with self.assertRaises(ValueError):
            collega_claude_desktop(blocco, cfg)
        self.assertEqual(cfg.read_text(encoding="utf-8"), "{non valido")   # non toccato


class TestDemo(Base):
    def test_demo_coerente(self):
        casa = crea_demo(Path(self._tmp.name) / "demo", date(2026, 12, 3))
        d = casa.cervello("universita").dati_dashboard("2026-12-03")
        self.assertEqual(len(d["concetti"]), 25)
        ids = {x["id"] for x in d["concetti"]}
        self.assertTrue(all(a["da"] in ids and a["a"] in ids for a in d["archi"]))
        self.assertGreater(d["storia"]["totali"]["ponti"], 5)
        self.assertTrue(any(v["radice"] for v in d["lacune"]["lacune"]))
        self.assertLess(len(d["ripassi"]), 25)
        self.assertEqual(len(d["inbox"]), 2)
        self.assertEqual(len(d["riprendi"]), 2)
        p = casa.cervello("personale").dati_dashboard("2026-12-03")
        self.assertEqual((len(p["concetti"]), p["ripassi"], p["lacune"]["lacune"]), (5, [], []))
        html = web.esporta(casa, Path(self._tmp.name) / "m.html", demo=True).read_text(encoding="utf-8")
        self.assertIn('"demo": true', html)
        self.assertNotIn(web.SEGNAPOSTO, html)
        self.assertNotIn(str(RADICE), html)


class TestMCP(unittest.TestCase):
    """Avvia il server vero come farebbe un assistente AI e gli parla via stdin/stdout."""

    def setUp(self):
        import os
        self._tmp = tempfile.TemporaryDirectory()
        self.radice = Path(self._tmp.name) / "vault"
        self.env = dict(os.environ, SINAPSI_VAULT=str(self.radice))
        self.p = None
        self.apri("universita")

    def apri(self, spazio):
        self.chiudi_processo()
        self.p = subprocess.Popen([sys.executable, str(RADICE / "sinapsi.py"), "mcp", "--spazio", spazio],
                                  env=self.env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL)
        self.n = 0

    def chiudi_processo(self):
        if self.p:
            self.p.stdin.close()
            self.p.wait(timeout=5)
            self.p.stdout.close()
            self.p = None

    def tearDown(self):
        self.chiudi_processo()
        self._tmp.cleanup()

    def chiedi(self, metodo, params=None, notifica=False):
        msg = {"jsonrpc": "2.0", "method": metodo}
        if params is not None:
            msg["params"] = params
        if not notifica:
            self.n += 1
            msg["id"] = self.n
        self.p.stdin.write((json.dumps(msg) + "\n").encode("utf-8"))
        self.p.stdin.flush()
        if notifica:
            return None
        r = json.loads(self.p.stdout.readline().decode("utf-8"))
        self.assertEqual(r["id"], self.n)
        return r

    def strumento(self, nome, **argomenti):
        r = self.chiedi("tools/call", {"name": nome, "arguments": argomenti})["result"]
        return r["isError"], r["content"][0]["text"]

    def test_sessione_completa(self):
        r = self.chiedi("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                       "clientInfo": {"name": "test", "version": "0"}})["result"]
        self.assertEqual(r["protocolVersion"], "2025-06-18")
        self.assertIn("tutor", r["instructions"])
        self.chiedi("notifications/initialized", notifica=True)
        strumenti = self.chiedi("tools/list")["result"]["tools"]
        self.assertEqual(len(strumenti), 20)
        nomi = {s["name"] for s in strumenti}
        for s in strumenti:
            self.assertEqual(s["inputSchema"]["type"], "object")
            self.assertTrue(set(s["inputSchema"]["required"]) <= set(s["inputSchema"]["properties"]))
        from sinapsi.regole import ISTRUZIONI_MCP, PROMPT
        import re
        citati = set(re.findall(r"\b[a-z]+_[a-z_]+\b", ISTRUZIONI_MCP + " ".join(p["testo"] for p in PROMPT.values())))
        citati -= {"da_ripassare"}
        self.assertTrue(citati <= nomi, citati - nomi)       # le regole non citano strumenti inesistenti

        err, _ = self.strumento("aggiungi_nota", titolo="Prodotto vettoriale", materia="Algebra",
                                contenuto="a × b perpendicolare; mano destra", fonte="Lez. 4")
        self.assertFalse(err)
        err, testo = self.strumento("aggiungi_nota", titolo="Forza di Lorentz", materia="Fisica 2",
                                    contenuto="F = q v × B (è un prodotto vettoriale)",
                                    prerequisiti=["Prodotto vettoriale"])
        self.assertFalse(err)
        self.assertEqual(json.loads(testo)["riferimenti_non_trovati"], [])
        err, testo = self.strumento("registra_risposta", concetto="Prodotto vettoriale", voto=1,
                                    errore="verso sbagliato")
        self.assertFalse(err)
        self.assertEqual(json.loads(self.strumento("lacune")[1])["lacune"], [])   # in bozza non conta
        self.assertEqual(len(json.loads(self.strumento("oggi")[1])["bozze_da_confermare"]), 3)
        err, testo = self.strumento("conferma_bozze")
        self.assertEqual(json.loads(testo)["non_riuscite"], [])
        err, testo = self.strumento("trova_collegati", argomento="Forza di Lorentz")
        primo = json.loads(testo)["collegati"][0]
        self.assertEqual(primo["titolo"], "Prodotto vettoriale")
        self.assertTrue(primo["ripassa_prima"])
        self.assertIn("×", testo)   # UTF-8 integro attraverso la pipe
        err, testo = self.strumento("lacune")
        self.assertEqual(json.loads(testo)["lacune"][0]["id"], "prodotto-vettoriale")

        # cervello attivo: cattura -> inbox -> nota con fonte -> archivio; chiudi -> oggi
        err, testo = self.strumento("cattura", testo="All'orale chiede sempre Gauss")
        file = json.loads(testo)["file"]
        err, testo = self.strumento("inbox")
        self.assertEqual(json.loads(testo)["elementi"][0]["file"], file)
        err, testo = self.strumento("archivia_cattura", file=file)
        self.assertFalse(err)
        self.strumento("ricorda", testo="Preferisce gli esempi numerici")
        self.strumento("chiudi", materia="Fisica 2", fatto="Lorentz", prossimo_passo="esercizi sul verso")
        err, testo = self.strumento("oggi")
        o = json.loads(testo)
        self.assertEqual((o["spazio"], o["inbox_da_smistare"]), ("universita", 0))
        self.assertEqual(o["riprendi_da_qui"][0]["prossimo_passo"], "esercizi sul verso")
        self.assertIn("esempi numerici", o["cosa_so_di_te"])
        err, testo = self.strumento("manutenzione")
        self.assertFalse(err)

        # errori: restano risposte ordinate, il server non muore
        err, testo = self.strumento("registra_risposta", concetto="Boh", voto=3)
        self.assertTrue(err)
        err, testo = self.strumento("aggiungi_nota", titolo="Senza materia")
        self.assertTrue(err)
        err, testo = self.strumento("archivia_cattura", file="../spazi.json")
        self.assertTrue(err)
        self.assertIn("error", self.chiedi("tools/call", {"name": "inesistente"}))
        self.assertIn("error", self.chiedi("metodo/sconosciuto"))
        self.p.stdin.write(b"non json\n")
        self.p.stdin.flush()
        self.assertEqual(json.loads(self.p.stdout.readline())["error"]["code"], -32700)

        prompts = self.chiedi("prompts/list")["result"]["prompts"]
        self.assertEqual({p["name"] for p in prompts},
                         {"studia", "spiega", "interrogami", "carica", "esame", "smista", "riordina"})
        testo = self.chiedi("prompts/get", {"name": "studia", "arguments": {"argomento": "Faraday"}})
        self.assertIn("Faraday", testo["result"]["messages"][0]["content"]["text"])
        self.assertEqual(self.chiedi("ping")["result"], {})

    def test_muro_tra_spazi(self):
        self.strumento("aggiungi_nota", titolo="Integrale di Riemann", materia="Analisi 1",
                       contenuto="somme di Riemann, area sotto la curva")
        self.strumento("conferma_bozze")
        self.apri("personale")
        self.strumento("aggiungi_nota", titolo="Paura dell'esame di Riemann", materia="Diario", tipo="diario",
                       contenuto="ansia per l'integrale di Riemann")
        self.strumento("conferma_bozze")
        # dal privato si vede l'aperto, come suggerimento marcato con lo spazio
        err, testo = self.strumento("trova_collegati", argomento="integrale di Riemann")
        self.assertEqual(json.loads(testo)["da_altri_spazi"][0]["spazio"], "Università")
        self.apri("universita")
        # dall'aperto il privato non esce, con nessuno strumento di lettura
        for nome, arg in (("trova_collegati", {"argomento": "integrale di Riemann paura esame"}),
                          ("cerca", {"domanda": "paura esame Riemann"}), ("oggi", {}), ("manutenzione", {}),
                          ("lacune", {}), ("inbox", {})):
            err, testo = self.strumento(nome, **arg)
            self.assertNotIn("Paura", testo, nome)
            self.assertNotIn("ansia", testo, nome)
        err, testo = self.strumento("leggi_nota", nota="Paura dell'esame di Riemann")
        self.assertTrue(err)


class TestWeb(unittest.TestCase):
    def setUp(self):
        from sinapsi.spazi import Casa
        self._tmp = tempfile.TemporaryDirectory()
        self.casa = Casa(Path(self._tmp.name) / "vault")
        self.c = self.casa.cervello()
        self.server = web.crea_server(self.casa, web.porta_libera())
        self.url = "http://127.0.0.1:%d" % self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self._tmp.cleanup()

    def get(self, percorso, **intestazioni):
        req = urllib.request.Request(self.url + percorso, headers=intestazioni)
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.read().decode("utf-8")

    def post(self, percorso, dati, **intestazioni):
        req = urllib.request.Request(self.url + percorso, data=json.dumps(dati).encode(), headers=intestazioni)
        with urllib.request.urlopen(req, timeout=5) as r:
            return json.loads(r.read().decode("utf-8"))

    def test_pagine_e_api(self):
        self.assertIn("<title>Sinapsi", self.get("/"))
        d = json.loads(self.get("/api/dati"))
        self.assertEqual((d["concetti"], d["spazio"]), ([], "universita"))
        self.assertIn("sinapsi-universita", d["collega"]["config"]["mcpServers"])
        self.assertEqual(json.loads(self.get("/api/dati?spazio=personale"))["spazio"], "personale")
        self.assertEqual(json.loads(self.get("/api/dati?spazio=sparito"))["spazio"], "universita")
        demo = json.loads(self.get("/api/dati?demo=1"))
        self.assertTrue(demo["demo"])
        self.assertEqual(len(demo["concetti"]), 25)
        self.assertEqual(len(self.c.vault.concetti()), 0)   # la demo non tocca il vault vero
        self.assertIn("Regole del tutor", json.loads(self.get("/api/contesto?argomento=x"))["testo"])

    def test_scrittura_protetta(self):
        self.c.aggiungi_concetto("Limite", "Analisi 1")
        with self.assertRaises(urllib.error.HTTPError) as e:
            self.post("/api/risposta", {"id": "limite", "voto": 4})         # senza intestazione
        self.assertEqual(e.exception.code, 403)
        with self.assertRaises(urllib.error.HTTPError) as e:
            self.get("/api/dati", Host="sito-cattivo.example")               # DNS rebinding
        self.assertEqual(e.exception.code, 403)
        ok = {"X-Sinapsi": "1"}
        r = self.post("/api/risposta", {"id": "limite", "voto": 4}, **ok)
        self.assertEqual(r["padronanza"], 4.0)
        with self.assertRaises(urllib.error.HTTPError) as e:
            self.post("/api/risposta", {"id": "limite", "voto": 9}, **ok)
        self.assertEqual(e.exception.code, 400)

    def test_cattura_e_nota_dalla_dashboard(self):
        ok = {"X-Sinapsi": "1"}
        f = self.post("/api/cattura", {"spazio": "personale", "testo": "Chiedere i documenti"}, **ok)["file"]
        self.assertEqual(len(self.c.vault.inbox()), 0)                       # finita nello spazio giusto
        self.post("/api/nota", {"spazio": "personale", "titolo": "Documenti borsa", "materia": "Cose da fare",
                                "contenuto": "Chiedere i documenti", "file": f}, **ok)
        p = self.casa.cervello("personale")
        nota = p.vault.concetti()["documenti-borsa"]
        self.assertEqual((nota["tipo"], nota["fonte"]), ("nota", "fonti/" + f))
        self.assertEqual(p.vault.inbox(), [])
        self.post("/api/spazio", {"nome": "Tesi", "privato": True}, **ok)
        self.assertIn("tesi", [s["id"] for s in self.casa.elenco()])
        for cattivo in ({"nome": ""}, {"nome": "Lavoro"}):
            with self.assertRaises(urllib.error.HTTPError) as e:
                self.post("/api/spazio", cattivo, **ok)
            self.assertEqual(e.exception.code, 400)


if __name__ == "__main__":
    unittest.main()
