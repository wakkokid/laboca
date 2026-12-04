# Specifica Tecnica e Piano Operativo: Generatore Carte "La Boca"

> **Istruzioni per l'agente (Antigravity):**
> Questo documento definisce l'architettura, gli algoritmi, le formule e i criteri di accettazione per implementare il generatore di carte di *La Boca*, il solver inverso per la valutazione oggettiva della difficoltà, il mazzo statico `server/cards.json`, la suite `pytest` e l'integrazione runtime.
> **Procedi in modo incrementale seguendo le 5 Fasi della Sezione 8.** Non passare alla fase successiva finché i test e le verifiche della fase corrente non risultano verdi.

---

## 1. Principi Architetturali e Single Source of Truth

1. **Unica fonte di verità (`server/game_logic.py`):**
   - Importa e riusa sempre `PIECE_DEFS`, `rotate_voxels`, `has_overhang` e `compute_projections` da `server/game_logic.py`.
   - **Non duplicare** mai le definizioni dei pezzi, delle rotazioni o delle proiezioni.
2. **Ispezione preliminare obbligatoria (Fase 0):**
   Prima di scrivere il solver o il generatore, ispeziona `server/game_logic.py` e annota le convenzioni esatte:
   - Quale asse rappresenta la profondità vista da `side_a` e `side_b` (es. `side_a` guarda lungo $+y$ da $y=0 \to 3$; `side_b` guarda lungo $-y$ da $y=3 \to 0$).
   - Se `side_b` specchia l'asse $x$ (ovvero la colonna $c$ su `side_b` corrisponde a $x = 3 - c$).
   - L'ordine delle righe in `side_a` e `side_b` (se riga `0` corrisponde a $z = \text{height} - 1$ oppure a $z = 0$).
   - Se i colori in `PIECE_DEFS` sono univoci per pezzo oppure condivisi tra più pezzi (costruisci sempre dinamicamente la mappa `color_to_piece_ids`).
3. **Dominio spaziale fedele al gioco fisico:**
   - Base $4 \times 4$: $x, y \in \{0, 1, 2, 3\}$.
   - Altezza massima **4 piani**: $z \in \{0, 1, 2, 3\}$, con `ALLOWED_HEIGHTS = (3, 4)`.
   - `height = 2` è escluso perché $4 \times 4 \times 2 = 32$ voxel satura l'intero parallelepipedo senza creare silhouette.
   - Volume totale fissato a `TOTAL_VOXELS = sum(len(p.voxels) for p in PIECE_DEFS)` ($32$ voxel con 11 pezzi).
4. **Separazione Offline / Runtime:**
   - Generazione e solver inverso girano **offline** sul PC di sviluppo tramite CLI (`python -m server.card_generator`).
   - Il Raspberry Pi carica solo `server/cards.json` una volta all'avvio tramite `server/card_store.py` (zero latenza in partita).
5. **Determinismo totale:**
   - Usa esclusivamente un'istanza locale `rng = random.Random(seed)` passata esplicitamente alle funzioni. Non usare mai lo stato globale del modulo `random`.

---

## 2. Architettura dei File

```text
server/
  game_logic.py        # [Esistente] SSOT: PIECE_DEFS, rotate_voxels, has_overhang, compute_projections
  card_generator.py    # [Nuovo] CLI offline: orbite, heightmap-first, solver inverso, scorer, selector
  cards.json           # [Nuovo] Mazzo statico verificato (~50 carte, ~80 KB)
  card_store.py        # [Nuovo] Loader in memoria di cards.json + estrazione anti-ripetizione
  room_manager.py      # [Modifica] Estrazione carta da card_store in start_game() / play_again()
tests/
  test_cards.py        # [Nuovo] Suite pytest di invarianti geometrici, proiettivi, unicità e solver
```

### Interfaccia CLI di `server/card_generator.py`

```bash
python -m server.card_generator \
  --target-easy 15 \
  --target-medium 20 \
  --target-hard 15 \
  --pool-size 3000 \
  --seed 42 \
  --preserve-card-1 \
  --output server/cards.json
```

- `--preserve-card-1`: mantiene l'attuale `card-1` come prima carta del mazzo, ma la valuta con il solver inverso e lo scorer per popolarne i metadati in modo coerente con le altre carte.

---

## 3. Strutture Dati e Schema JSON

### 3.1 Strutture Python (`server/card_generator.py`)

```python
from dataclasses import dataclass

Voxel = tuple[int, int, int]       # (x, y, z)
Grid2D = list[list[str | None]]    # shape [height][4], valore = color_id o None

@dataclass(frozen=True)
class PieceOrientation:
    piece_id: str
    color: str
    voxels: tuple[Voxel, ...]      # normalizzati con min_x = min_y = min_z = 0, ordinati
    dx: int                        # span su X (1..4)
    dy: int                        # span su Y (1..4)
    dz: int                        # span su Z (1..4)
    is_vertical: bool              # True se dz > min_dz del pezzo

@dataclass(frozen=True)
class Placement:
    piece_id: str
    color: str
    orientation_idx: int
    origin: Voxel                  # (ox, oy, oz)
    voxels: frozenset[Voxel]       # coordinate assolute nella griglia 4x4x4

@dataclass
class CardMetrics:
    height: int                    # 3 o 4
    solution_count: int            # 1..MAX_SOLUTIONS
    solver_truncated: bool         # True se raggiunto MAX_SOLUTIONS
    hidden_pieces: int             # pezzi con 0 voxel visibili su A e B
    hidden_piece_ids: list[str]
    occluded_voxel_ratio: float    # frazione di voxel non visibili su A né su B
    one_sided_pieces: int          # pezzi visibili esattamente su 1 lato
    asymmetric_ray_ratio: float    # frazione raggi non vuoti con colore A != colore B
    vertical_pieces: int           # pezzi con is_vertical == True nella soluzione minima
    bridge_pieces: int             # pezzi a z >= 1 appoggiati su >= 2 pezzi distinti
    scores: dict[str, float]       # s_hidden, s_rigidity, s_comm, s_geom
```

### 3.2 Schema di `server/cards.json`

```json
{
  "schema_version": 1,
  "generator_seed": 42,
  "max_height": 4,
  "piece_count": 11,
  "cards": [
    {
      "id": "card-1",
      "title": "Carta #1",
      "height": 4,
      "difficulty": "medium",
      "difficulty_score": 48.6,
      "side_a": [
        [null, "red", "blue", null],
        ["green", "red", "blue", "yellow"]
      ],
      "side_b": [
        [null, "blue", "red", null],
        ["yellow", "blue", "red", "green"]
      ],
      "metrics": {
        "solution_count": 4,
        "solver_truncated": false,
        "hidden_pieces": 1,
        "hidden_piece_ids": ["piece_k"],
        "occluded_voxel_ratio": 0.4375,
        "one_sided_pieces": 4,
        "asymmetric_ray_ratio": 0.75,
        "vertical_pieces": 3,
        "bridge_pieces": 3
      },
      "reference_solution": [
        {
          "piece_id": "piece_a",
          "voxels": [[0, 0, 0], [1, 0, 0], [0, 1, 0]]
        }
      ]
    }
  ]
}
```

---

## 4. Stadio 1 — Orbite e Generatore "Heightmap-First"

Perché **Heightmap-First** invece del piazzamento sequenziale dal pezzo più grande al più piccolo?
Piazzare sempre i blocchi da 4 voxel per primi su $z = 0$ introduce un bias verso piramidi piatte. Poiché `has_overhang == False` implica che ogni colonna $(x, y)$ è piena da $z = 0$ fino a una certa altezza $H[x][y]$ senza buchi, il volume occupato da qualsiasi soluzione valida coincide con una **heightmap** $4 \times 4$:

$$\sum_{x=0}^{3}\sum_{y=0}^{3} H[x][y] = 32, \qquad H[x][y] \in \{0, \dots, h_{\text{target}}\}, \qquad \max_{x,y} H[x][y] = h_{\text{target}} \in \{3, 4\}$$

### 4.1 Pre-calcolo delle orbite reali (`precompute_orbits`)

Per ogni pezzo in `PIECE_DEFS`:
1. Esegui una BFS partendo dai voxel base e applicando le rotazioni elementari di $90^\circ$ esposte da `rotate_voxels` (solo rotazioni proprie del cubo, max 24 orientazioni; **mai riflessioni**).
2. Normalizza ogni orientazione traslandola in modo che $\min(x) = \min(y) = \min(z) = 0$ e ordinando la tupla di voxel.
3. Deduplica le orientazioni.
4. Calcola `min_dz = min(o.dz for o in piece_orbits)` e imposta `is_vertical = (o.dz > min_dz)`.
5. Pre-calcola tutti i `Placement` legali dentro la griglia $4 \times 4 \times 4$.

### 4.2 Campionamento della Heightmap (`sample_heightmap`)

Scegli uniformemente uno dei tre profili per garantire varietà di silhouette:
- **`compact` ($h_{\text{target}} = 3$):** poche o nessuna cella a $0$, altezze in $\{1, 2, 3\}$.
- **`stepped` ($h_{\text{target}} = 4$):** $2\text{--}4$ celle a $0$, $2\text{--}4$ colonne a $4$, resto distribuito su $\{1, 2, 3\}$.
- **`skyline` ($h_{\text{target}} = 4$):** $4\text{--}6$ celle a $0$, $4\text{--}6$ colonne a $4$ (crea tagli netti e incastri verticali).

```python
def sample_heightmap(rng: random.Random, profile: str) -> tuple[list[list[int]], int]:
    h_target = 3 if profile == "compact" else 4
    grid = [[2 for _ in range(4)] for _ in range(4)]  # somma iniziale = 32

    if profile == "compact":
        # Perturbazioni casuali mantenendo valori in [0, 3] e max == 3
        zeros_target, max_target = rng.randint(0, 2), rng.randint(2, 6)
    elif profile == "stepped":
        zeros_target, max_target = rng.randint(2, 4), rng.randint(2, 4)
    else:  # skyline
        zeros_target, max_target = rng.randint(4, 6), rng.randint(4, 6)

    # Esegui passi casuali (+1 su una cella, -1 su un'altra) preservando somma == 32
    # e guidando il conteggio di 0 e h_target verso i target del profilo.
    # Verifica finale: sum == 32 e max(grid) == h_target.
    ...
```

Converti la heightmap nel volume target:

```python
target_volume = frozenset(
    (x, y, z)
    for x in range(4)
    for y in range(4)
    for z in range(grid[x][y])
)
```

### 4.3 Tassellamento Exact Cover 3D con MRV (`tile_volume`)

```python
def tile_volume(
    target_volume: frozenset[Voxel],
    all_placements: dict[str, list[Placement]],
    rng: random.Random,
    max_nodes: int = 4_000,
) -> list[Placement] | None:
    # 1. Filtra i piazzamenti interamente contenuti in target_volume
    valid_by_piece = {
        pid: [p for p in plist if p.voxels.issubset(target_volume)]
        for pid, plist in all_placements.items()
    }
    if any(len(plist) == 0 for plist in valid_by_piece.values()):
        return None

    # 2. Indicizza per voxel: voxel -> lista di piazzamenti che lo coprono
    by_voxel: dict[Voxel, list[Placement]] = {v: [] for v in target_volume}
    for plist in valid_by_piece.values():
        for p in plist:
            for v in p.voxels:
                by_voxel[v].append(p)

    nodes = 0
    used_pieces: set[str] = set()
    covered: set[Voxel] = set()
    chosen: list[Placement] = []

    def backtrack() -> bool:
        nonlocal nodes
        if len(covered) == len(target_volume):
            return True
        nodes += 1
        if nodes > max_nodes:
            return False

        # Euristica MRV: scegli il voxel scoperto con meno piazzamenti compatibili
        best_voxel = None
        best_candidates = None
        for v in target_volume:
            if v in covered:
                continue
            cands = [
                p for p in by_voxel[v]
                if p.piece_id not in used_pieces and p.voxels.isdisjoint(covered)
            ]
            if not cands:
                return False
            if best_candidates is None or len(cands) < len(best_candidates):
                best_voxel = v
                best_candidates = cands
                if len(best_candidates) == 1:
                    break

        assert best_candidates is not None
        rng.shuffle(best_candidates)
        for p in best_candidates:
            used_pieces.add(p.piece_id)
            covered.update(p.voxels)
            chosen.append(p)
            if backtrack():
                return True
            chosen.pop()
            covered.difference_update(p.voxels)
            used_pieces.remove(p.piece_id)
        return False

    if backtrack():
        return chosen
    return None
```

---

## 5. Stadio 2 — Solver Inverso da `(side_a, side_b)`

Una carta è definita **solo** da `(side_a, side_b)`. Il solver inverso misura quante configurazioni 3D distinte soddisfano le due proiezioni, fermandosi a `MAX_SOLUTIONS = 50` (con budget di sicurezza `MAX_SOLVER_NODES = 150_000`).

### 5.1 Potatura Statica (prima della ricerca)

Adatta gli indici `(x, y, z)` alle convenzioni verificate in `compute_projections`. Per ogni raggio `(x, z)` con $0 \le x < 4$ e $0 \le z < \text{height}$:
1. **Raggi vuoti:** se la cella su `side_a` è `None` (e specularmente su `side_b`), tutti i 4 voxel `(x, 0..3, z)` sono `FORBIDDEN`.
2. **Chiusura anti-sbalzo verso l'alto:** se `(x, y, z)` è `FORBIDDEN`, allora ogni `(x, y, z')` con $z' > z$ è `FORBIDDEN`.
3. **Filtro sui `Placement`:** scarta un piazzamento $P$ del pezzo $p$ (colore $c$) se:
   - interseca `FORBIDDEN`;
   - occupa `(x, y, z)` con $z > 0$ e `(x, y, z - 1)` è `FORBIDDEN`;
   - occupa il voxel di frontiera lato A (es. $y = 0$) con $c \ne c_a$, oppure non lascia alcun voxel libero non-`FORBIDDEN` più vicino al lato A quando $c \ne c_a$;
   - simmetricamente per il lato B (es. $y = 3$ con $c \ne c_b$).

### 5.2 Ricerca con MRV e Forward Checking

- **Scelta del prossimo pezzo (MRV):** scegli il pezzo non ancora piazzato con il minor numero di piazzamenti compatibili con lo stato corrente. (I pezzi visibili sulle facce hanno pochissimi piazzamenti e vengono risolti subito; i pezzi nascosti restano per ultimi.)
- **Controlli incrementali dopo ogni piazzamento $P$:**
  1. **Compatibilità raggi A e B:** per ogni raggio `(x, z)` toccato da $P$, se il voxel occupato più vicino al lato A ha colore $\ne c_a$, verifica che esista almeno un voxel libero non-`FORBIDDEN` davanti a esso; altrimenti backtrack. Simmetricamente per il lato B.
  2. **Copertura colori:** per ogni raggio `(x, z)` non ancora soddisfatto sul lato A (o B), se nessun pezzo rimanente ha colore $c_a$ (o $c_b$), backtrack immediato.
  3. **Budget di sostegno anti-sbalzo:** calcola l'insieme dei voxel di supporto mancanti sotto i voxel attualmente occupati (fino a $z = 0$). Se uno di questi è `FORBIDDEN` oppure il loro numero supera i voxel ancora da piazzare (`remaining_voxels`), backtrack immediato.
- **Foglia (tutti gli 11 pezzi piazzati):** verifica `not has_overhang(state)` e `compute_projections(state, height) == (side_a, side_b)`. Registra la soluzione deduplicando tramite firma `frozenset((p.piece_id, p.voxels) for p in state)`.
- **Timeout:** se `nodes >= MAX_SOLVER_NODES` e `len(solutions) < MAX_SOLUTIONS`, marca la carta come `ambiguous_timeout` e scartala dal pool.

---

## 6. Stadio 3 — Valutazione Difficoltà e Selezione del Mazzo

### 6.1 Soluzione di riferimento per le metriche

Tra tutte le `N_sol` soluzioni trovate dal solver, calcola le metriche strutturali sulla **soluzione più semplice**, cioè quella che minimizza la tupla:

```python
(hidden_pieces, vertical_pieces, bridge_pieces, occluded_voxel_ratio)
```

### 6.2 Formule dello Score (scala $0\text{--}100$, calibrata su `height ∈ {3, 4}`)

$$D = 0.30\,S_{\text{hidden}} + 0.30\,S_{\text{rigidity}} + 0.25\,S_{\text{comm}} + 0.15\,S_{\text{geom}}$$

Dove ciascuna componente è compresa in $[0, 100]$:

1. **Occlusione ($S_{\text{hidden}}$, peso 30%):**
   $$S_{\text{hidden}} = \min\!\left(100,\; 35 \cdot h_{\text{hidden}} + 40 \cdot \mathrm{clamp}_{0,1}\!\left(\frac{r_{\text{occ}} - 0.25}{0.35}\right)\right)$$
   - $h_{\text{hidden}}$: numero di pezzi con 0 voxel visibili su `side_a` e `side_b`.
   - $r_{\text{occ}}$: frazione dei 32 voxel totali non visibili né da A né da B.

2. **Rigidità ($S_{\text{rigidity}}$, peso 30%):**
   $$S_{\text{rigidity}} = \frac{100}{\log_2(1 + N_{\text{sol}})}$$
   - Vale $100$ per soluzione unica ($N_{\text{sol}} = 1$), $63.1$ per $2$, $43.1$ per $4$, $17.6$ per $50$.

3. **Carico comunicativo ($S_{\text{comm}}$, peso 25%):**
   $$S_{\text{comm}} = 0.65 \cdot \min\!\left(100,\; 100 \cdot \frac{n_{\text{one}}}{7}\right) + 0.35 \cdot (100 \cdot r_{\text{asym}})$$
   - $n_{\text{one}}$: numero di pezzi visibili esattamente su 1 lato (solo A o solo B).
   - $r_{\text{asym}}$: frazione di raggi non vuoti in cui il colore visto da A è diverso dal colore visto da B.

4. **Geometria 3D ($S_{\text{geom}}$, peso 15%):**
   $$S_{\text{geom}} = 30 \cdot \mathbb{I}[\text{height} = 4] + \min\!\left(45,\; 45 \cdot \frac{n_{\text{vert}}}{6}\right) + \min\!\left(25,\; 25 \cdot \frac{n_{\text{bridges}}}{5}\right)$$
   - $n_{\text{vert}}$: numero di pezzi con `is_vertical == True`.
   - $n_{\text{bridges}}$: numero di pezzi con almeno un voxel a $z \ge 1$ che poggiano su $\ge 2$ pezzi distinti sottostanti.

### 6.3 Fasce e Guardrail

```python
def classify_difficulty(score: float, m: CardMetrics) -> str:
    if score < 35.0 and m.hidden_pieces == 0 and m.solution_count >= 2:
        return "easy"
    if score > 65.0 and (
        m.solution_count <= 3
        or (m.hidden_pieces >= 1 and m.solution_count <= 6)
    ):
        return "hard"
    return "medium"
```

### 6.4 Filtri di Qualità, Deduplicazione Canonica e Selezione Diversificata

1. **Deduplicazione canonica:**
   Sia `mirror_h(grid)` la griglia con ogni riga invertita (`row[::-1]`). Due carte sono equivalenti in gioco se hanno la stessa chiave canonica:
   ```python
   def canonical_key(side_a: Grid2D, side_b: Grid2D):
       a_t = tuple(tuple(r) for r in side_a)
       b_t = tuple(tuple(r) for r in side_b)
       ma_t = tuple(tuple(reversed(r)) for r in side_a)
       mb_t = tuple(tuple(reversed(r)) for r in side_b)
       return min((a_t, b_t), (b_t, a_t), (ma_t, mb_t), (mb_t, ma_t))
   ```
2. **Scarto carte degeneri:**
   Scarta qualsiasi carta che abbia:
   - `side_a == mirror_h(side_b)` (costruzione piatta/simmetrica);
   - `one_sided_pieces < 2`;
   - meno di 6 colori distinti complessivi tra `side_a` e `side_b`.
3. **Selezione greedy diversificata per fascia:**
   Per ciascuna fascia (`easy`, `medium`, `hard`), seleziona iterativamente dal pool il candidato che massimizza la distanza di Hamming minima sulle celle di `(side_a, side_b)` rispetto alle carte già scelte, penalizzando la ripetizione dello stesso `hidden_piece_id` e mantenendo un buon mix di `height = 3` e `height = 4` (più `height = 3` in `easy`, prevalentemente `height = 4` in `hard`).

---

## 7. Suite `pytest` (`tests/test_cards.py`)

Implementa i seguenti test automatici su tutte le carte in `server/cards.json`:

1. **`test_schema_and_metadata`:**
   - `schema_version == 1`, `id` univoci, `difficulty in {"easy", "medium", "hard"}`, `height in {3, 4}`.
   - `len(side_a) == height`, `len(side_b) == height`, ogni riga ha 4 colonne.
2. **`test_reference_solution_geometry`:**
   - Esattamente tutti gli 11 `piece_id` di `PIECE_DEFS`, 32 voxel totali senza sovrapposizioni.
   - Tutti i voxel in $0 \le x, y < 4$, $0 \le z < \text{height}$, con $\max(z) == \text{height} - 1$.
   - Ogni pezzo normalizzato appartiene a `precompute_orbits()[piece_id]` (nessun pezzo specchiato).
   - `has_overhang(reference_solution) is False`.
3. **`test_projections_match`:**
   - `compute_projections(reference_solution, height) == (side_a, side_b)`.
4. **`test_silhouette_mirror_invariant`:**
   - Per ogni riga `r` e colonna `c`, `(side_a[r][c] is None) == (side_b[r][3 - c] is None)` (adattare `3 - c` se `game_logic.py` non specchia `side_b`).
5. **`test_canonical_uniqueness_and_quality`:**
   - Tutti i `canonical_key` del mazzo sono distinti.
   - Nessuna carta ha `side_a == mirror_h(side_b)`.
6. **`test_solver_consistency_sample`:**
   - Su un campione (es. 3 carte per fascia), riesegui `solve_from_projections` verificando che `solution_count` coincida con `cards.json` e che `reference_solution` sia tra le soluzioni trovate.
7. **`test_generator_determinism_smoke`:**
   - Genera 3 carte in memoria due volte con lo stesso `seed` e verifica l'uguaglianza esatta.

---

## 8. Piano di Implementazione Incrementale (Checkpoint)

Esegui le fasi in ordine e verifica ogni checkpoint prima di proseguire:

- **Fase 0 — Analisi `server/game_logic.py`:**
  Leggi `PIECE_DEFS`, `rotate_voxels`, `has_overhang`, `compute_projections` e l'attuale `card-1`. Conferma le convenzioni di assi, specchiamento e righe.
- **Fase 1 — Orbite + Generatore Heightmap-First (`server/card_generator.py`):**
  Implementa `precompute_orbits`, `sample_heightmap`, `tile_volume`.
  *Checkpoint:* genera 50 configurazioni 3D valide in $< 2$ secondi, verifica `not has_overhang` su tutte e stampa la distribuzione di `height` e `vertical_pieces`.
- **Fase 2 — Solver Inverso + Scorer:**
  Implementa `solve_from_projections`, `compute_metrics`, `score_card`, `classify_difficulty`.
  *Checkpoint:* esegui il solver su `card-1` e su 20 carte generate; verifica che il tempo medio per carta sia $< 100\text{ ms}$ e che `reference_solution` sia sempre ritrovata dal solver.
- **Fase 3 — CLI, Generazione `server/cards.json` e `tests/test_cards.py`:**
  Implementa deduplicazione canonica, selezione diversificata e CLI. Genera il mazzo iniziale (es. 15 Facili, 20 Medie, 15 Difficili) preservando `card-1`.
  *Checkpoint:* esegui `pytest tests/test_cards.py` (tutti verdi) e stampa un riepilogo tabellare del mazzo (conteggi per fascia, `height`, media `solution_count`, media `hidden_pieces`).
- **Fase 4 — Integrazione Runtime (`server/card_store.py`, `server/room_manager.py`, UI):**
  - Crea `server/card_store.py` con caricamento unico all'avvio e filtro opzionale per difficoltà.
  - Aggiorna `Room.start_game()` e `Room.play_again()` con una *shuffle bag* (o `recent_card_ids`) per evitare ripetizioni consecutive.
  - Espone al frontend `id`, `title`, `difficulty`, `difficulty_score`, `height` (mostrando il badge es. `Carta #12 — Media`). **Non** inviare `reference_solution` al client durante la partita attiva.
  *Checkpoint:* esegui l'intera suite `pytest` esistente + nuovi test per verificare zero regressioni.