# RPGmaster

A lightweight, offline, terminal-based RPG built in standard-library Python 3. Designed to run cleanly on desktop terminals and mobile shells like **a-Shell** or **iSH** with zero external dependencies.

Follow **Rikito** from his hometown shops—clearing out bakery rats, picking up strawberry cake for HP, and chatting with townsfolk—into branching adventures across deserts, mountain dungeons, lush forests, and frozen cities.

## Features
- **Modular `.txt` Chapters:** Launch any chapter directly (`python3 rpgmaster.py Ice-City.txt`) or travel between chapters via player choices.
- **Classic Text Commands:**
  - **Explore & Interact:** `move` / `go` / `travel`, `look` / `inspect`, `open door`, `open chest`, `talk`
  - **Shops & Gear:** `buy`, `sell`, `upgrade`
  - **Combat & Recovery:** `attack`, `skills`, `weapons`, `magic`, `heal`
  - **Progress & System:** `status` / `stats`, `inventory` / `inv`, `save`, `load`, `quit` / `exit`
- **Local JSON Save State:** Saves Rikito's stats, level, gold, inventory, equipped gear, and progress locally without touching repository files.
- **Zero Dependencies:** Runs on standard Python 3 with ANSI terminal colors—ready for offline play anywhere.

## Quick Start

### 1. Clone and Run
```bash
git clone [https://github.com/freaker126/rpgmaster.git](https://github.com/freaker126/rpgmaster.git)
cd rpgmaster
python3 rpgmaster.py
