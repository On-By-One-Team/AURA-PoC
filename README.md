<div align="center">
  <img src="https://raw.githubusercontent.com/On-By-One-Team/On-By-One.github.io/main/assets/logo.png" width="200" alt="Logo On-By-One">
  <h1>On-By-One</h1>
</div>

<h2>AURA-PoC</h2>
<p>Questo <em>repository</em> ospita il codice del Proof of Concept (PoC) realizzato dal gruppo <strong>On-By-One</strong> (Gruppo 1) del primo lotto del corso di Ingegneria del Software (A.A. 2026/27, Università degli Studi di Padova) per il progetto <strong>AURA</strong> proposto da <strong>Vimar S.p.A.</strong></p>
<p>L'obiettivo è l'integrazione tra la domotica Vimar (KNX IoT 3rd party API) e servizi AI tramite protocollo MCP (Model Context Protocol).</p>

<h2>Il PoC</h2>

Server MCP (SDK ufficiale Python `mcp` v2, classe `MCPServer`) che espone come **Tools** tre casi d'uso:
accesso, elenco impianti dell'account, stato di una luce. Funziona con dati simulati; il backend reale
(API KNX IoT con OAuth2) è predisposto ma il mapping delle risposte Vimar è ancora da scrivere.

### Struttura

```
src/aura/
  server.py          layer MCP sottile: definisce i tool, converte gli errori, logga durata e esito
  light_service.py   logica applicativa: validazione input, ricerca luce, cache topologia
  cache.py           cache TTL della topologia (mai dello stato), chiave = utente + plant_id
  models.py          forme dei dati (output dei tool)
  config.py          impostazioni da variabili AURA_*
  errors.py          errori applicativi
  oauth.py           login MyVimar (authorization code), refresh automatico del token
  backends/          base.py (contratto) | fake.py (simulatore) | knx_api.py (API reali, da completare)
  client/            agente di chat: collega un LLM compatibile OpenAI al server (client MCP)
scripts/             demo_client.py, check_knx_api.py
tests/               unit/ integration/ e2e/
```
Dipendenze interne: `server → light_service → (cache, backends/base)`; `backends/knx_api → oauth`.
Il server non conosce quale backend usa: viene scelto in `main()` con `AURA_BACKEND`.

### Installazione e avvio

```bash
uv sync
cp config.env.example config.env        # poi modificalo
uv run --env-file config.env aura-server        # server HTTP su http://127.0.0.1:8000/mcp
uv run scripts/demo_client.py                   # in un altro terminale: demo dei 3 casi d'uso
```
Senza `config.env` il server parte in stdio con dati simulati (`uv run aura-server`).

### Test

```bash
uv run pytest tests/unit tests/integration --cov=aura --cov-fail-under=75   # unit + integration
uv run pytest tests/e2e                                                      # server vero via HTTP
```

### API KNX reali e OAuth2

1. In `config.env` imposta `AURA_KNX_BASE_URL` e le variabili `AURA_OAUTH_*` (valori Vimar). `AURA_OAUTH_REDIRECT_URI` deve essere identica a quella autorizzata.
2. `uv run --env-file config.env aura-login`: apre il login MyVimar, ascolta su localhost:5000 e salva i token (`.aura_tokens.json`, permessi 600).
3. `uv run --env-file config.env scripts/check_knx_api.py` verifica URL e token.
4. Avvia il server con `AURA_BACKEND=knx`. Il token viene rinnovato prima di ogni chiamata.

### Scelte di progetto

- Solo MCP **Tools** (niente Resources), come concordato con Vimar.
- Il server è **senza stato** rispetto all'impianto scelto: `plant_id` è sempre un parametro; lo ricorda il modello.
- L'autenticazione resta lato server: nessun tool restituisce token.
- Nessun tool di scrittura nel PoC.

<h2>Documentazione</h2>
<p>La documentazione di progetto è disponibile nel repository dedicato <a href="https://github.com/On-By-One-Team/On-By-One.github.io"><strong>On-By-One.github.io</strong></a> e consultabile tramite il nostro <a href="https://on-by-one-team.github.io/On-By-One.github.io/"><strong>sito internet dedicato</strong></a>.</p>

<h2>Contatti</h2>
<p>Puoi contattarci all'indirizzo email <a href="mailto:onbyone.swe@gmail.com">onbyone.swe@gmail.com</a>.</p>

<h2>Componenti del gruppo</h2>
<div align="center">
  <table>
    <tr>
      <th>Nome</th>
      <th>Matricola</th>
      <th>Email</th>
    </tr>
    <tr>
      <td>Sara Ballardin</td>
      <td align="center">2101048</td>
      <td><a href="mailto:sara.ballardin.1@studenti.unipd.it">sara.ballardin.1@studenti.unipd.it</a></td>
    </tr>
    <tr>
      <td>Shuhui Chen</td>
      <td align="center">2138001</td>
      <td><a href="mailto:shuhui.chen@studenti.unipd.it">shuhui.chen@studenti.unipd.it</a></td>
    </tr>
    <tr>
      <td>Simone Giuliano</td>
      <td align="center">2145591</td>
      <td><a href="mailto:simone.giuliano@studenti.unipd.it">simone.giuliano@studenti.unipd.it</a></td>
    </tr>
    <tr>
      <td>Alvise Greggio</td>
      <td align="center">2141004</td>
      <td><a href="mailto:alvise.greggio@studenti.unipd.it">alvise.greggio@studenti.unipd.it</a></td>
    </tr>
    <tr>
      <td>Daniele Nuzzaci</td>
      <td align="center">2139039</td>
      <td><a href="mailto:daniele.nuzzaci@studenti.unipd.it">daniele.nuzzaci@studenti.unipd.it</a></td>
    </tr>
    <tr>
      <td>Federico Temporin</td>
      <td align="center">2146764</td>
      <td><a href="mailto:federico.temporin.1@studenti.unipd.it">federico.temporin.1@studenti.unipd.it</a></td>
    </tr>
    <tr>
      <td>Tommaso Zorzetto</td>
      <td align="center">2148629</td>
      <td><a href="mailto:tommaso.zorzetto@studenti.unipd.it">tommaso.zorzetto@studenti.unipd.it</a></td>
    </tr>
  </table>
</div>
<hr>
<p align="center"><strong>© 2026 On-By-One. Tutti i diritti riservati.</strong></p>
