# AGENTS.md

Progetto: AURA (capitolato C1 Vimar), server e client MCP per le
KNX IoT 3rd Party API v2.1.0. Fase attuale: Proof of Concept.

## Vincoli dal capitolato
- Autenticazione verso KNX IoT solo con OAuth2.
- Per gli aggiornamenti di impianto, il capitolato preferisce
  Subscription (push). Per il polling chiedere prima al gruppo.
- Mai committare credenziali, token o URL reali dell'impianto.
- Dipendenze solo con licenze compatibili con la licenza del repo.

## Processo
Convenzioni di commit, branching e definition of done: <a href="https://on-by-one-team.github.io/On-By-One.github.io/docs/pdf/gestionali/norme-di-progetto/norme-di-progetto-documentazione.pdf"><strong>norme di progetto (documentazione)</strong></a>


## Come aggiornare questo file
Aggiungere una riga solo quando viene decisa una convenzione
o quando un agente sbaglia ripetutamente la stessa cosa.