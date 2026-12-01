# 1. Backend FastAPI + WebSocket con frontend Three.js senza build step

Status: accepted

## Context
L'applicazione deve girare su un Raspberry Pi come web server leggero per partite cooperative in 2 giocatori, con vista 3D interattiva nel browser e possibile futura estensione a chat vocale push-to-talk.

## Decision
Usiamo un unico processo Python (FastAPI + WebSocket) appoggiato al `.venv` esistente, che serve direttamente file statici HTML/CSS/JS con Three.js in formato ES Modules senza toolchain Node.js o build step. Per un'eventuale futura chat vocale push-to-talk, il WebSocket esistente fungerà da signaling server per WebRTC peer-to-peer.

## Consequences
- Deployment su Raspberry Pi ridotto a un singolo servizio su una sola porta, senza dipendenze Node.js.
- L'interfaccia 2D (lobby, chat, controlli) è gestita in JavaScript vanilla invece che tramite un framework a componenti come React.
