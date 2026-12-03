# Sinapsi

Un second brain per l'università e per il resto. Ricorda quello che studi, collega le
materie tra loro, ti dice dove hai lacune, ti prepara agli esami e ti fa trovare ogni
volta il punto da cui ripartire.

- **Funziona con l'AI che preferisci.** Sinapsi è la memoria, l'assistente è il tutor.
- **Resta sul tuo computer.** Nessun account, nessun server: i dati sono file di testo
  in una cartella.
- **Niente da installare oltre a Python.** Nessuna libreria esterna.

## Avvio in 2 minuti

1. Installa [Python](https://www.python.org/downloads/) 3.8 o successivo, se non lo hai
   (su Windows spunta "Add python.exe to PATH").
2. Scarica questa cartella (pulsante verde **Code → Download ZIP**) ed estraila.
3. Doppio clic su:
   - **Windows:** `avvia.bat`
   - **Mac:** `avvia.command` (la prima volta: tasto destro → Apri)
   - **Linux:** `./avvia.sh`

Si apre la dashboard nel browser. Clicca **Guarda un esempio** per vedere come sarà
quando avrai i tuoi dati: è tutto inventato.

## Collega la tua AI

La sezione **Collega la tua AI** della dashboard ha tutto pronto. Tre strade:

1. **App desktop di Claude.** Da un terminale nella cartella di Sinapsi:
   `python sinapsi.py collega --claude-desktop`. Aggiunge Sinapsi alla configurazione
   dell'app senza toccare il resto e ne fa una copia di sicurezza. Poi chiudi e riapri l'app.
2. **Altri assistenti che supportano server MCP locali.** Copia il blocco di
   configurazione dalla dashboard (ha già i percorsi del tuo computer) nelle impostazioni
   MCP dell'assistente.
3. **Qualsiasi altra chat, anche da browser o telefono.** Scrivi cosa stai studiando,
   premi *Prepara* e incolla il testo all'inizio della chat. In questa modalità l'AI non
   può salvare: a fine sessione ti dà un riepilogo da registrare.

Un server locale funziona solo con app installate sul computer dove c'è Sinapsi. Le chat
nel browser e sul telefono non possono raggiungerlo: per quelle c'è la strada 3.

## Cosa dire all'AI

| Tu dici | Cosa succede |
|---|---|
| "Sto studiando la legge di Faraday" | Cerca le note collegate e ti fa i rimandi: "ti ricordi il flusso?" |
| "Carica questi appunti di Analisi" | Trasforma appunti o slide in concetti e propone i collegamenti |
| "Spiegami il flusso di un campo" | Spiegazione a tre livelli con le tue fonti |
| "Interrogami" | Domande una alla volta, voto 0-5, aggiorna padronanza e ripassi |
| "Cosa non so?" | Lacune, con il prerequisito da cui ripartire |
| "Segnati che…" | Finisce nella inbox, da smistare dopo |
| "Smista la inbox" | Propone le note da ricavare dalle catture e aspetta il tuo sì |
| "Riordina il cervello" | Doppioni, note isolate, errori ricorrenti: una proposta alla volta |
| "Per oggi basta" | Chiude la sessione e scrive da dove ripartire |
| "Preparami all'esame di Fisica 2" | Piano di ripasso e simulazione d'esame |

## Cosa lo rende un cervello e non un archivio

- **Riprendi da qui.** Ogni sessione si chiude con il prossimo passo; la successiva si
  apre da lì.
- **Cattura senza pensarci.** Un riquadro nella dashboard, un comando, una frase all'AI,
  o un file trascinato nella cartella `inbox`. Si smista dopo; l'originale resta in `fonti`.
- **Manutenzione.** Trova doppioni, note isolate, rimandi rotti, errori che ripeti. Propone
  e basta: nessuna nota viene modificata senza il tuo sì.
- **Impara come sei.** `profilo.md` raccoglie come studi, cosa ti riesce difficile, i tuoi
  obiettivi, ogni riga con la sua origine. Lo leggi e lo correggi quando vuoi.
- **Non solo studio.** Oltre ai concetti (che si ripassano) ci sono note libere, persone,
  decisioni, diario e idee sbagliate da correggere.

## Spazi: università, personale, lavoro

Ogni spazio è un cervello separato con note, inbox, storia e profilo propri. Al primo avvio
ne trovi tre, vuoti: **Università** (aperto), **Personale** e **Lavoro** (privati).

Per crearne un altro, per esempio "Tesi":

- **Dalla dashboard:** sezione **Cervello**, scrivi il nome, scegli se è privato e conferma.
- **Dal terminale:** `python sinapsi.py spazi --crea Tesi`. Nasce privato; aggiungi `--aperto`
  per farlo leggere anche dalle sessioni degli altri spazi.

Se usavi già Sinapsi senza lo spazio Lavoro, crealo allo stesso modo.

- Uno spazio è **aperto** o **privato**.
- Un'AI si collega a **uno** spazio. In più può leggere solo gli spazi aperti.
- Uno spazio privato lo legge soltanto l'AI che colleghi tu a quello spazio.

Limiti da conoscere: la separazione è garantita dagli strumenti di Sinapsi. Un assistente
che ha accesso libero ai file del computer può comunque aprire la cartella. E tutto ciò
che un'AI legge viene inviato al servizio che la fornisce: "privato" significa che non
esce senza una tua scelta, non che resta sul computer una volta collegato.

## La dashboard

- **Oggi:** cattura veloce, riprendi da qui, ripassi del giorno, esami in arrivo.
- **Mappa:** il grafo delle note. L'anello mostra la padronanza, le linee scure sono
  i ponti tra materie diverse.
- **La mia storia:** costanza, andamento della padronanza, diario di tutto ciò che hai fatto.
- **Lacune:** i concetti deboli e la loro causa probabile nei prerequisiti.
- **Ripasso:** schede veloci, utilizzabili anche senza AI.
- **Cervello:** inbox da smistare, cosa sa di te, proposte di manutenzione, spazi.

`python sinapsi.py esporta` salva la mappa in un unico file HTML da condividere. Gli spazi
privati restano fuori, salvo `--spazio nome`. Nel file ci sono il testo di **tutte** le note
(anche di tipo persona e diario), le etichette, le fonti (i nomi dei file catturati sono
nascosti), la padronanza, i voti, le lacune, le date degli esami e le statistiche di studio. Non ci sono inbox, bozze, profilo, diario delle attività ed errori. Aprilo e
controllalo prima di condividerlo.

## Dove sono i miei dati

```
vault/
  spazi.json                             elenco degli spazi, aperti o privati
  universita/
    materie/fisica-2/legge-di-faraday.md una nota per idea
    inbox/                               da smistare (puoi trascinarci file)
    fonti/                               originali già smistati
    esami/fisica-2/appello-gennaio.md    temi d'esame e indicazioni del docente
    profilo.md                           cosa il cervello sa di te
    diario.jsonl                         la storia: sessioni, verifiche, collegamenti
  personale/ …
  lavoro/ …
```

**Obsidian:** apri `vault/` (o un singolo spazio) come vault. Ogni nota contiene i
`[[link]]` verso prerequisiti e collegamenti, quindi il grafo di Obsidian li mostra. La
sezione "Collegamenti" in fondo alla nota è generata: modifica i collegamenti
nell'intestazione, non lì.

Se in uno spazio c'è `storia-simulata.jsonl` (stesso formato del diario), la pagina *La mia
storia* mostra anche quegli eventi, segnati come simulati. Il tutor non li usa.

Per il backup basta copiare la cartella. `vault/` è esclusa da Git: se pubblichi un fork,
i tuoi dati non vengono caricati. Per tenerla altrove imposta la variabile `SINAPSI_VAULT`, meglio
se fuori dalla cartella di Sinapsi. Sinapsi mette comunque nei dati un file `.gitignore` che
dice a Git di ignorarli: non cancellarlo. Attenzione ad archivi e file copiati a mano.

## Come funziona

- **Padronanza** (0-5): media mobile dei voti delle verifiche.
- **Ripassi:** ripetizione spaziata con l'algoritmo SM-2, lo stesso schema di Anki.
- **Collegamenti:** quelli *confermati* li decidi tu; quelli *suggeriti* nascono dalla
  somiglianza dei testi e l'AI deve chiederti conferma prima di salvarli.
- **Lacune:** un concetto debole (sotto 3) viene ricondotto ai prerequisiti deboli da
  cui dipende.

La ricerca è per parole, non per significato: trova bene le note che condividono termini,
meno quelle legate solo dal senso. In quei casi il collegamento lo propone l'AI.

## Per chi sviluppa

```
python -m unittest discover -s tests -v
```

`sinapsi/vault.py` (file), `motore.py` (logica), `spazi.py` (spazi), `mcp_server.py`
(server MCP stdio), `web.py` + `dashboard.html` (dashboard), `regole.py` (regole del
tutor), `demo.py` (esempio).

Licenza MIT.
