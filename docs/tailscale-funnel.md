# Pubblicazione su Raspberry Pi con Tailscale Funnel

Guida rapida per esporre `laboca` su Internet con HTTPS gratuito tramite **Tailscale Funnel** (senza aprire porte sul router).

## 1. Installazione e login Tailscale

```bash
curl -fsSL https://tailscale.com/install.sh | sh
sudo tailscale up
```

Aprire nel browser il link mostrato dal terminale e completare il login.

## 2. Configurazione nella Tailscale Admin Console

In <https://login.tailscale.com/admin/dns>:
1. Attivare **MagicDNS**.
2. Attivare **HTTPS Certificates**.

## 3. Preparazione e avvio di `laboca` (porta 8081)

```bash
cd laboca
uv venv
uv pip install -r requirements.txt

# Avvio in ascolto sulla porta 8081
LABOCA_PORT=8081 .venv/bin/python -m server.main
```

> Suggerimento: eseguire il server dentro `tmux`, `screen` o un servizio `systemd` per mantenerlo attivo dopo la chiusura della sessione SSH.

## 4. Attivazione di Tailscale Funnel

```bash
sudo tailscale funnel --bg 8081
```

- Al primo utilizzo, se richiesto dal terminale, aprire il link mostrato per abilitare Funnel nella policy della tailnet e rilanciare il comando.
- L'opzione `--bg` mantiene il funnel attivo in background anche dopo i riavvii del Raspberry Pi.
- L'app sarà raggiungibile pubblicamente all'indirizzo `https://<nome-nodo>.<tailnet>.ts.net`.

## 5. Comandi utili

- Verificare stato e URL attivo:
  ```bash
  tailscale funnel status
  ```
- Disattivare il funnel sulla porta HTTPS (443):
  ```bash
  sudo tailscale funnel --https=443 off
  ```
