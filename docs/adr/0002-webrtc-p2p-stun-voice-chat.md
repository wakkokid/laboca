# 2. Voice chat WebRTC P2P con solo STUN, opt-in esplicito e modalità solo ascolto

Status: accepted

## Context
L'applicazione gira su un Raspberry Pi dietro Tailscale Funnel e richiede una voice-chat push-to-talk (con ascolto continuo anche durante la trasmissione e toggle opzionale per microfono aperto) tra i due giocatori nella stessa Stanza, evitando di far passare il traffico audio dal server.

## Decision
Usiamo WebRTC peer-to-peer diretto sfruttando il WebSocket `/ws` esistente come solo canale di signaling e server STUN pubblici di default, senza relay audio sul Raspberry Pi e senza un server TURN preconfigurato (mantenendo però la lista `iceServers` configurabile in `config.json` per un eventuale TURN futuro). L'attivazione avviene su consenso esplicito (*opt-in*) di entrambi gli Slot occupati della Stanza, richiede un contesto sicuro (HTTPS o `localhost`), supporta la modalità Solo Ascolto quando il microfono manca o viene negato e resta attiva dalla fase di attesa fino all'uscita dalla Stanza o alla disattivazione manuale.

## Consequences
- Zero traffico audio, banda upload e carico CPU aggiuntivi sul Raspberry Pi; latenza minima su router domestici compatibili con UDP hole punching.
- In reti con NAT simmetrico (es. alcune connessioni cellulari 4G/5G/CGNAT o firewall aziendali) il collegamento P2P diretto fallisce e la UI mostra un avviso diagnostico, finché non venga configurato un server TURN esterno in `config.json`.
- L'accesso al microfono non è disponibile su connessioni HTTP non locali (es. IP LAN senza HTTPS), dove viene mostrato un avviso esplicito.
