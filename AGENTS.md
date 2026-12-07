# AGENTS

Questo repository è **agnostico rispetto all’harness** (Grok, Claude Code, Cursor, Copilot, Codex, Antigravity, …). Non cerca skill in `.claude/`, `.cursor/` o `.grok/`.

1. Leggi **`agent.md`** prima di geometria, slicing o comandi macchina, e carica la scheda hardware della stampante configurata in **`.u1/profile.json`** (catalogo in **`printers/`**).
2. Alla **prima sessione** (se manca `.u1/profile.json`), segui **`skills/configuring-printer/SKILL.md`**: lancia `python scripts/u1 discover` e proponi Modalità Rapida o Guidata prima di generare pezzi.
3. Le procedure stanno in **`skills/<nome>/SKILL.md`**. Per un pezzo stampabile parti da **`skills/u1-pipeline/SKILL.md`**. Parla sempre in modo semplice, una domanda alla volta, niente gergo inutile.
4. Un solo CLI deterministico: **`python scripts/u1 <comando>`** (JSON su stdout, diagnostica su stderr). Vietato inventare G-code a mano o vertici STL.
5. **Tre livelli di autonomia opt-in** nel profilo utente:
   - **Livello 0 (default rapido):** `models/<nome>/part.3mf` + apertura nello slicer (`u1 open`).
   - **Livello 1 (semi-auto):** `u1 slice` validato + riepilogo umano (tempo/grammi) + `u1 printer upload` (`print=false`).
   - **Livello 2 (stampa guidata):** come Livello 1 + `u1 printer preflight` deterministico nel codice + conferma esplicita su piatto libero (`AVVIA STAMPA` o `START PRINT`).
6. Ambiente: `scripts/bootstrap.ps1` (Windows) o `scripts/bootstrap.sh` (macOS/Linux) — usano `uv` direttamente senza richiedere Python di sistema — poi `python scripts/u1 doctor`. Dettagli in `docs/REQUIREMENTS.md`.
