# Quale Python cliccare in VS Code (senza sapere cos’è Python)

Non devi “imparare Python”. Devi solo dire a VS Code **quale cassetta degli attrezzi usare**.

Sul computer possono esserci più Python, come più calcolatrici. Quella giusta per questo progetto è quella **dentro la cartella del progetto**, non quella “del sistema”.

Il bootstrap ha già creato una cassetta chiusa chiamata **`.venv`** (è una cartella). Dentro c’è Python **3.12**.  
Se VS Code sceglie **3.14** (o un altro numero), sta usando la calcolatrice sbagliata: i comandi del progetto possono fallire in modo strano.

Non serve capire i numeri. Serve questo: **deve comparire `.venv` e 3.12**.

---

## Mac (30 secondi)

1. Apri **questa cartella del progetto** in VS Code (File → Open Folder).
2. Tieni premuto **Cmd** e **Shift**, poi premi **P**.
   Compare in alto una barra di ricerca.
3. Scrivi: `interprete`  
   Clicca la riga **Python: Select Interpreter**  
   (in italiano a volte: **Python: Seleziona interprete**).
4. Nella lista, clicca la riga che contiene **entrambe** queste cose:
   - `.venv`
   - `3.12`
5. Fatto. Non serve rifarlo ogni volta, solo su questo progetto.

**Sbagliata:** una riga con `3.14` e *senza* `.venv`.  
**Giusta:** qualcosa tipo  
`Python 3.12.x ('.venv': venv) ./.venv/bin/python`

---

## Windows (30 secondi)

1. Apri **questa cartella del progetto** in VS Code (File → Open Folder).
2. Tieni premuto **Ctrl** e **Shift**, poi premi **P**.
3. Scrivi: `interprete`  
   Clicca **Python: Select Interpreter**.
4. Clicca la riga con **`.venv`** e **`3.12`**.  
   Su Windows il percorso finisce con `Scripts\python.exe` (è normale).

**Sbagliata:** `3.14` o “Python globale” / “Windows Store”.  
**Giusta:** `.venv\Scripts\python.exe` con 3.12.

---

## Come capisci che ha funzionato

In basso a destra in VS Code, sulla barra blu/scura, dovrebbe comparire **Python 3.12**.  
Se vedi **3.14**, ripeti i passi sopra.

Poi, nell’IDE, chiedi all’assistente:

> Controlla l’ambiente con `python scripts/u1 doctor`

Se `ok` è `true`, puoi chiedere il primo oggetto da stampare.

---

## Se la lista è vuota o non c’è “Select Interpreter”

Manca l’estensione Python. In VS Code:

1. Icona **quadratini** a sinistra (Extensions).
2. Cerca `Python` (editore: Microsoft).
3. Installa.
4. Riprova **Python: Select Interpreter**.

Oppure, dalla cartella del progetto, lancia di nuovo:

- Mac: `python3 scripts/bootstrap.py`
- Windows: `powershell -ExecutionPolicy Bypass -File scripts\bootstrap.ps1`

Il bootstrap crea `.venv` e prova a installare l’estensione da solo.
