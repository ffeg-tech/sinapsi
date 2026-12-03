"""Dati di esempio: uno studente del primo anno, sei settimane di studio su quattro materie.

Servono per vedere la dashboard prima di avere dati propri. Sono generati rispetto
alla data di oggi e sono sempre uguali (nessuna casualità non controllata).
"""
from __future__ import annotations

import random
from datetime import date, datetime, timedelta

from .motore import Cervello
from .spazi import Casa

A, G, F1, F2 = "Analisi 1", "Algebra lineare", "Fisica 1", "Fisica 2"

# (titolo, materia, fonte, prerequisiti, collegamenti, testo, voti nelle verifiche)
CONCETTI = [
    ("Limite", A, "Lezione 4, dispensa cap. 3", [], [],
     "Il limite di f(x) per x che tende a x0 è il valore a cui f si avvicina, anche se in x0 "
     "non è definita.\n\nDefinizione: per ogni ε > 0 esiste δ > 0 tale che |f(x) − L| < ε "
     "quando 0 < |x − x0| < δ.", [3, 4, 5]),
    ("Vettori", G, "Lezione 1, slide 5-14", [], [],
     "Un vettore ha modulo, direzione e verso. In componenti: v = (v1, v2, v3).\n\n"
     "Somma componente per componente; prodotto per uno scalare allunga o accorcia.", [4, 5, 5]),
    ("Derivata", A, "Lezione 9, dispensa cap. 5", ["Limite"], [],
     "La derivata è il limite del rapporto incrementale:\n\nf'(x) = lim h→0 [f(x+h) − f(x)] / h\n\n"
     "Geometricamente è la pendenza della retta tangente; fisicamente è una velocità di variazione.",
     [3, 4, 4, 5]),
    ("Prodotto scalare", G, "Lezione 3, slide 2-9", ["Vettori"], [],
     "a · b = |a||b| cos θ = a1b1 + a2b2 + a3b3. Il risultato è un numero.\n\n"
     "Vale zero se i vettori sono perpendicolari: misura quanto uno è 'lungo' l'altro.", [4, 4]),
    ("Velocità e accelerazione", F1, "Lezione 2, Mazzoldi cap. 1", ["Derivata", "Vettori"],
     ["applicazione:Derivata"],
     "v = dx/dt, a = dv/dt. La velocità è la derivata della posizione rispetto al tempo, "
     "l'accelerazione è la derivata della velocità.", [4, 5]),
    ("Prodotto vettoriale", G, "Lezione 4, slide 3-12", ["Vettori"], [],
     "a × b è un vettore perpendicolare ad a e b, di modulo |a||b| sin θ. "
     "Il verso si trova con la regola della mano destra.\n\nAttenzione: a × b = − b × a.",
     [2, 1, 2]),
    ("Integrale definito", A, "Lezione 15, dispensa cap. 8", ["Limite", "Derivata"], [],
     "L'integrale definito di f tra a e b è il limite delle somme di Riemann: "
     "l'area con segno sotto il grafico.", [3, 3, 4]),
    ("Leggi di Newton", F1, "Lezione 5, Mazzoldi cap. 2", ["Velocità e accelerazione", "Vettori"], [],
     "1) Un corpo non soggetto a forze mantiene il suo stato di moto.\n2) F = m a.\n"
     "3) A ogni azione corrisponde una reazione uguale e contraria.", [4, 4, 5]),
    ("Matrici", G, "Lezione 7, slide 1-15", ["Vettori"], [],
     "Una matrice m×n rappresenta un'applicazione lineare. Il prodotto righe per colonne "
     "corrisponde alla composizione di due applicazioni.", [3, 4]),
    ("Teorema fondamentale del calcolo", A, "Lezione 17, dispensa cap. 8",
     ["Derivata", "Integrale definito"], [],
     "Se F' = f allora l'integrale di f tra a e b vale F(b) − F(a). "
     "Derivare e integrare sono operazioni inverse.", [3, 4]),
    ("Lavoro ed energia", F1, "Lezione 9, Mazzoldi cap. 4",
     ["Leggi di Newton", "Integrale definito", "Prodotto scalare"], ["applicazione:Prodotto scalare"],
     "Il lavoro è l'integrale di F · ds lungo il percorso. Teorema dell'energia cinetica: "
     "L = ΔK. Per forze conservative L = −ΔU.", [3, 4]),
    ("Determinante", G, "Lezione 9, slide 4-10", ["Matrici"], [],
     "Il determinante dice di quanto una matrice scala aree e volumi. "
     "Se vale zero la matrice non è invertibile.", [3, 3]),
    ("Momento angolare", F1, "Lezione 13, Mazzoldi cap. 6", ["Leggi di Newton", "Prodotto vettoriale"],
     [], "L = r × p. Il momento delle forze è M = r × F e vale dL/dt = M: "
         "se M = 0 il momento angolare si conserva.", [2, 2]),
    ("Serie di Taylor", A, "Lezione 21, dispensa cap. 7", ["Derivata"], [],
     "f(x) ≈ f(x0) + f'(x0)(x − x0) + f''(x0)(x − x0)²/2 + …\n\n"
     "Approssima una funzione con un polinomio vicino a x0.", [3]),
    ("Campo elettrico", F2, "Lezione 2, slide 6-20", ["Vettori", "Leggi di Newton"], [],
     "E = F / q: la forza per unità di carica. Per una carica puntiforme "
     "E = k q / r², diretto radialmente.", [4, 4]),
    ("Equazioni differenziali lineari", A, "Lezione 24, dispensa cap. 10",
     ["Derivata", "Integrale definito"], [],
     "y' + a(x) y = b(x) si risolve con il fattore integrante. Per quelle del secondo "
     "ordine a coefficienti costanti si cercano soluzioni del tipo e^(λx).", [3, 2]),
    ("Potenziale elettrico", F2, "Lezione 4, slide 3-11", ["Campo elettrico", "Lavoro ed energia"],
     ["analogia:Lavoro ed energia"],
     "V è l'energia potenziale per unità di carica. La differenza di potenziale è "
     "l'integrale di −E · ds: è il lavoro per unità di carica cambiato di segno.", [3, 4]),
    ("Oscillatore armonico", F1, "Lezione 16, Mazzoldi cap. 8",
     ["Leggi di Newton", "Equazioni differenziali lineari"], ["applicazione:Serie di Taylor"],
     "m x'' = −k x, con soluzione x(t) = A cos(ωt + φ) e ω = √(k/m). "
     "Vicino a un minimo ogni potenziale è approssimabile con una molla.", [3]),
    ("Flusso di un campo", F2, "Lezione 5, slide 2-8",
     ["Campo elettrico", "Prodotto scalare", "Integrale definito"], [],
     "Il flusso di E attraverso una superficie è l'integrale di E · n dA: "
     "conta quante linee di campo attraversano la superficie.", [2, 3, 2]),
    ("Legge di Gauss", F2, "Lezione 6, slide 1-14", ["Flusso di un campo"], [],
     "Il flusso di E attraverso una superficie chiusa vale Q_interna / ε0. "
     "Utile quando c'è simmetria (sfera, cilindro, piano).", [3]),
    ("Campo magnetico", F2, "Lezione 11, slide 2-16", ["Vettori"], [],
     "B è generato da cariche in moto e correnti. Le linee di campo sono chiuse: "
     "il flusso di B attraverso una superficie chiusa è sempre zero.", [3, 4]),
    ("Forza di Lorentz", F2, "Lezione 12, slide 4-9", ["Campo magnetico", "Prodotto vettoriale"],
     ["stessa-matematica:Momento angolare"],
     "F = q (E + v × B). La parte magnetica è perpendicolare alla velocità: "
     "curva la traiettoria ma non compie lavoro.", [2, 2]),
    ("Legge di Faraday", F2, "Lezione 15, slide 3-12",
     ["Flusso di un campo", "Campo magnetico", "Derivata"], [],
     "La f.e.m. indotta è −dΦ/dt, dove Φ è il flusso di B attraverso il circuito. "
     "Il segno meno è la legge di Lenz.", [2]),
    ("Autovalori e autovettori", G, "Lezione 14, slide 2-18", ["Matrici", "Determinante"], [],
     "A v = λ v: un autovettore non cambia direzione sotto A. Gli autovalori sono le "
     "radici di det(A − λI) = 0.", []),
    ("Circuito RLC", F2, "Lezione 18, slide 5-15",
     ["Legge di Faraday", "Equazioni differenziali lineari"], ["analogia:Oscillatore armonico"],
     "L q'' + R q' + q/C = 0. È la stessa equazione dell'oscillatore smorzato: "
     "L fa da massa, 1/C da costante elastica, R da attrito.", []),
]

ERRORI = {
    "Prodotto vettoriale": "Sbagliato il verso: regola della mano destra applicata al contrario",
    "Momento angolare": "Scritto L = p × r invece di r × p",
    "Forza di Lorentz": "Verso della forza sbagliato per una carica negativa",
    "Flusso di un campo": "Dimenticato il coseno tra campo e normale alla superficie",
    "Legge di Faraday": "Confuso flusso di B con flusso di E; segno della f.e.m.",
    "Equazioni differenziali lineari": "Errore nel fattore integrante",
}


def crea_demo(radice, oggi: date = None) -> Casa:
    oggi = oggi or date.today()
    casa = Casa(radice)
    cervello = casa.cervello("universita")
    caso = random.Random(7)
    inizio = oggi - timedelta(days=44)

    def momento(giorno: date, ora: int) -> str:
        return datetime(giorno.year, giorno.month, giorno.day, ora, caso.randrange(0, 59)).isoformat()

    giorni_studio = {}
    verifiche = []
    for i, (titolo, materia, fonte, prereq, link, testo, voti) in enumerate(CONCETTI):
        giorno = inizio + timedelta(days=round(i * 1.6))
        if giorno.weekday() == 6:      # la domenica si riposa
            giorno += timedelta(days=1)
        if giorno > oggi:
            continue
        cervello.aggiungi_concetto(titolo, materia, testo, fonte, prereq, link,
                                   quando=momento(giorno, 10 + i % 6))
        giorni_studio.setdefault(giorno, (materia, titolo))
        passo = giorno
        for n, voto in enumerate(voti):
            passo = passo + timedelta(days=(1, 4, 9, 12)[n])
            if passo.weekday() == 6:
                passo += timedelta(days=1)
            if passo <= oggi:
                verifiche.append((passo, titolo, materia, voto))
    # ripasso recente dei concetti che vanno bene: non tutto deve risultare "da ripassare"
    for i, (titolo, materia, _f, _p, _l, _t, voti) in enumerate(CONCETTI):
        if len(voti) >= 2 and voti[-1] >= 4:
            verifiche.append((oggi - timedelta(days=1 + i % 5), titolo, materia, voti[-1]))
    for giorno, titolo, materia, voto in sorted(verifiche):
        cervello.registra_risposta(titolo, voto, "Domanda di ripasso su: " + titolo,
                                   ERRORI.get(titolo, "") if voto < 3 else "",
                                   quando=momento(giorno, 17))
        giorni_studio.setdefault(giorno, (materia, "Ripasso"))
    for giorno, (materia, argomento) in sorted(giorni_studio.items()):
        cervello.registra_sessione(materia, argomento, caso.choice((30, 45, 45, 60, 75, 90)),
                                   quando=momento(giorno, 9))
    cervello.imposta_esame(F2, (oggi + timedelta(days=19)).isoformat(), quando=momento(oggi - timedelta(days=20), 12))
    cervello.imposta_esame(A, (oggi + timedelta(days=41)).isoformat(), quando=momento(oggi - timedelta(days=20), 12))
    cervello.aggiungi_materiale_esame(
        F2, "Appello di esempio",
        "1) Enuncia la legge di Gauss e calcola il campo di una sfera carica uniformemente.\n"
        "2) Una spira ruota in un campo magnetico uniforme: calcola la f.e.m. indotta.\n"
        "3) Scrivi l'equazione di un circuito RLC serie e discuti lo smorzamento.")

    # cervello attivo: da dove riprendere, cose da smistare, cosa sa di te
    ieri = oggi - timedelta(days=1)
    cervello.chiudi(F2, "Ripasso di flusso e legge di Gauss", "Rifare gli esercizi sul flusso "
                    "attraverso superfici inclinate, poi passare a Faraday", 45, quando=momento(ieri, 19))
    cervello.chiudi(A, "Equazioni differenziali del primo ordine", "Tre esercizi sul fattore "
                    "integrante dalla dispensa cap. 10", 60, quando=momento(oggi - timedelta(days=3), 19))
    cervello.cattura("Il prof ha detto che all'orale chiede sempre la dimostrazione della legge di "
                     "Gauss per la sfera. Controllare sul libro.", "Orale Fisica 2", quando=momento(ieri, 11))
    cervello.cattura("Idea: l'induttanza si comporta come una massa, 'resiste' ai cambiamenti di "
                     "corrente. Vale anche per il condensatore come molla?", quando=momento(oggi - timedelta(days=9), 16))
    cervello.ricorda("Capisco meglio partendo da un esempio numerico e solo dopo dalla formula",
                     quando=momento(oggi - timedelta(days=30), 10))
    cervello.ricorda("Studio meglio la mattina; la sera solo ripasso", quando=momento(oggi - timedelta(days=22), 10))
    cervello.ricorda("Sbaglia spesso i versi nei prodotti vettoriali", "dedotto dalle verifiche, confermato da te",
                     quando=momento(oggi - timedelta(days=6), 10))

    personale = casa.cervello("personale")
    g = oggi - timedelta(days=12)
    personale.aggiungi_concetto("Obiettivi del semestre", "Obiettivi", "Dare Fisica 2 a gennaio e Analisi 1 "
                                "a febbraio. Media sopra il 26.", tipo="nota", quando=momento(g, 10))
    personale.aggiungi_concetto("Metodo di studio che funziona", "Metodo", "Blocchi da 45 minuti, "
                                "telefono in un'altra stanza, ripasso la sera con le schede.",
                                tipo="nota", quando=momento(g + timedelta(days=2), 10))
    personale.aggiungi_concetto("Gruppo di studio del giovedì", "Persone", "Con Marta e Luca in "
                                "biblioteca, dalle 15. Marta è forte in Analisi.", tipo="persona",
                                collegamenti=["correlato:Metodo di studio che funziona"],
                                quando=momento(g + timedelta(days=4), 10))
    personale.aggiungi_concetto("Erasmus sì o no", "Decisioni", "Deciso di fare domanda per il terzo "
                                "anno. Serve il B2 di inglese entro giugno.", tipo="decisione",
                                collegamenti=["correlato:Obiettivi del semestre"],
                                quando=momento(g + timedelta(days=7), 10))
    personale.aggiungi_concetto("Certificazione B2 inglese", "Obiettivi", "Iscriversi alla sessione "
                                "di maggio. Due ore a settimana.", tipo="nota",
                                collegamenti=["correlato:Erasmus sì o no"], quando=momento(g + timedelta(days=8), 10))
    personale.cattura("Chiedere in segreteria i documenti per la borsa di studio", quando=momento(ieri, 9))
    personale.ricorda("Vuole fare la magistrale all'estero", quando=momento(g, 11))
    return casa
