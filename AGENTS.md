# AGENTS

Questo repository è **agnostico rispetto all’harness** (Grok, Claude Code, Cursor, Copilot, Codex, …). Non cerca skill in `.claude/`, `.cursor/` o `.grok/`.

1. Leggi **`agent.md`** prima di geometria, G-code o comandi macchina. La sezione **11** dice come parlare: l’utente non è un esperto, una domanda alla volta, foto/URL/misure prima del CAD.
2. Le procedure stanno in **`skills/<nome>/SKILL.md`**. Per un pezzo stampabile parti da `skills/u1-pipeline/SKILL.md`.
3. Gli strumenti sono un solo CLI: `python scripts/u1 <comando>` (JSON su stdout). Non inventare G-code né vertici STL.
4. Consegna di default: **`models/<nome>/part.3mf`** da aprire in Snapmaker Orca. Niente Moonraker/API se l’utente non le chiede.
5. Ambiente: `python scripts/bootstrap.py` (macOS/Windows; wrapper `bootstrap.sh` / `bootstrap.ps1`) poi `python scripts/u1 doctor`. Dettagli in `docs/REQUIREMENTS.md`.
