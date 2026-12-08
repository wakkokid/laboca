# La Boca Online

Gioco cooperativo online a 2 giocatori ispirato a *La Boca*, in cui i partecipanti costruiscono insieme una struttura 3D su una griglia condivisa a partire da due viste 2D opposte e segrete.

## Language

**Base**:
La griglia orizzontale 4×4 su cui vengono posizionati i pezzi per formare la struttura 3D.
_Avoid_: Tavolo, piano, scacchiera

**Pezzo**:
Uno degli 11 blocchi tridimensionali colorati standard che compongono il set completo del gioco e devono essere tutti utilizzati sulla Base.
_Avoid_: Blocco, mattoncino, cubo

**Carta**:
La scheda della sfida corrente, composta da due proiezioni ortogonali 2D opposte (Lato A e Lato B); ciascun giocatore vede esclusivamente il proprio lato.
_Avoid_: Schema, livello, enigma

**Stanza**:
Uno spazio di gioco nella lobby (numero configurabile, default 4) dotato di due Slot; la partita inizia quando entrambi gli Slot hanno confermato la partecipazione (tick).
_Avoid_: Lobby, tavolo, sessione

**Slot**:
Una delle due posizioni di una Stanza (Lato A o Lato B) che assegna al giocatore la prospettiva sulla Base e il corrispondente lato della Carta.
_Avoid_: Posto, squadra, fazione

**Riserva**:
L'area attorno alla Base che contiene i Pezzi non ancora posizionati sulla griglia 4×4.
_Avoid_: Magazzino, inventario, vassoio

**In Manipolazione**:
Lo stato di un Pezzo attualmente selezionato da un giocatore: è evidenziato, bloccato per l'altro giocatore e temporaneamente escluso dal calcolo della gravità fino al rilascio.
_Avoid_: Selezionato, afferrato, in volo

**Sbalzo**:
Condizione temporaneamente ammessa durante il gioco ma non valida per la vittoria, in cui almeno una cella di un Pezzo a quota `z > 0` ha spazio vuoto direttamente sotto di sé (`z - 1`).
_Avoid_: Sporgenza, ponte, sospensione

### Canale Vocale

**Canale Vocale**:
Il collegamento audio diretto e opzionale condiviso esclusivamente tra i due Slot occupati di una stessa Stanza, attivo su consenso di entrambi dalla fase di attesa fino all'uscita dalla Stanza.
_Avoid_: Chiamata, stanza vocale, conferenza, audio globale

**Solo Ascolto**:
La condizione di uno Slot collegato al Canale Vocale senza microfono disponibile, che riceve la voce dell'altro Slot ma non può trasmettere.
_Avoid_: Senza audio, muto, spettatore

**Push-to-Talk**:
La modalità di trasmissione predefinita sul Canale Vocale in cui uno Slot invia voce solo mentre il comando viene tenuto attivo, mantenendo sempre attivo l'ascolto dell'altro Slot.
_Avoid_: Walkie-talkie, premi per parlare

**Microfono Aperto**:
La modalità di trasmissione opzionale sul Canale Vocale in cui uno Slot invia audio in modo continuo senza mantenere attivo il comando Push-to-Talk.
_Avoid_: Open mic, vivavoce, sempre attivo


