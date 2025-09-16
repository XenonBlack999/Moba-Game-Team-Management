# Team Management CLI (SQLite, Offline)

A simple, offline-friendly **Team & Player management** tool built with Python and SQLite.  
It tracks teams, players, matches (“battles”), per-player stats, standings, win rates, and a Top‑5 players board — all from the terminal.

---

## ✨ Features

- **Teams**
  - Add/list teams (list shows **member count**)
  - Team details (with roster)
  - Standings + **win rate** (from finished matches)
  - Safe delete (handles matches/players with confirmations)

- **Players**
  - Add/list players
  - Player scores (**points/assists** from `player_stats`)
  - **Player win rate** (from participation + match results)
  - **Top 5 players** (points → assists → win% → GP)

- **Battles / Matches**
  - Record finished matches (home/away, score)
  - Pick **rosters** per team for each match
  - List battles & view battle details (with rosters)

- **Storage**
  - Uses a single `app.db` SQLite file (no server required)
  - Deterministic schema (compatible with new SQLite)
  - Auto-migration for older `teams` table `CHECK` issues

---

## 📦 Project Layout

```
.
├── main.py        # Menu-driven app (Teams & Players)
├── database.py    # DB schema, queries, battle helpers, metrics, migration
└── app.db         # (created at first run)
```

- Run **`main.py`** for the Teams/Players app.
- `database.py` contains all DB logic + the Battle helpers.  
  You can expose a Battle menu in `main.py` at any time (see below).

---

## 🚀 Quick Start

1) **Prereqs**
- Python 3.8+ (standard library only; no pip installs needed)
- SQLite is bundled with Python (`sqlite3`)

2) **Run**
```bash
python3 main.py
```

The first run initializes `app.db` and views. If you have an older DB made with a non-deterministic `CHECK` on `teams`, the migration in `database.py` will fix it automatically.

> Prefer a clean slate?
> ```bash
> rm -f app.db
> python3 main.py
> ```

---

## 🧭 Using the App

### Teams Menu (from `main.py`)
```
== Team Management ==
1. Add new Team
2. Team list                     # shows member count (not names)
3. Team score                    # standings with Win%
4. Team Detail                   # shows roster (names)
5. Remove Team                   # safe delete; can force-delete matches too
6. Back to Main Menu
```

### Players Menu (from `main.py`)
```
== Players Management ==
1. Add new Player
2. Players list
3. Players score                 # totals + Win%
4. Player Details                # profile + metrics
5. Remove Player
6. Back to Main Menu
```

### Battles (Matches)
The battle functions live in `database.py`:
- `add_battle()` – create a finished match, choose rosters
- `list_battles()` – list matches with **roster counts**
- `battle_detail()` – show scores + both rosters

To expose these in `main.py`, add a “Battle Management” menu that calls those functions — or run `database.py` as a standalone for a quick utility menu.

---

## 📊 What is Calculated?

- **Team standings & Win%**  
  From *finished* matches (rows in `matches` with `status='finished'`).  
  Points: win=3, draw=1, loss=0.  
  Win% = wins / games played.

- **Player Win%**  
  From **roster participation** (`battle_roster`) + match outcomes.  
  If a player is on the roster of the winning team, they get a win, etc.

- **Player Scores (points/assists)**  
  From `player_stats` (optional but recommended). If you don’t record stats, totals are 0, but Win% still works via rosters.

- **Top 5 players**  
  Sorted by: `total_points DESC, total_assists DESC, win_rate DESC, gp DESC, full_name ASC`.

---

## 🗄️ Data Model (ER)

- `teams` 1─* `players`  
- `matches` (home_team_id, away_team_id)  
- `battle_roster` (player participation per match & team)  
- `player_stats` (per player per match, for points/assists/etc.)

**Key notes**
- Deleting a **team** is restricted if referenced by matches; the app offers a **force delete** option that first deletes those matches (cascades to `battle_roster` and `player_stats`) and then deletes the team (players cascade from team).
- Deleting a **player** cascades from `players` into `player_stats` and `battle_roster`.

---

## 🧠 Views & Metrics (under the hood)

- `v_player_totals` – per-player totals of points/assists  
- `v_team_standings` – classic table (W/D/L/GF/GA/Points)  
- `v_team_metrics` – standings + GP, GD, **Win%**  
- `v_player_metrics` – per-player **GP/W/D/L/Win% + totals**

These are regenerated automatically by `init_db()`.

---

## 🛡️ Safe Delete of Teams

When you choose **Remove Team**:
1. The tool shows how many **players** and **matches** reference the team.
2. If matches exist, you can type **`DELETE MATCHES`** to:
   - delete those matches (and all `player_stats` / `battle_roster` rows tied to them),
   - then delete the team (its players are removed via cascade).

If you don’t confirm, nothing is deleted.

---

## 🛠️ Adding Stats

To get **player points/assists** into the views, you need `player_stats` rows. You can:
- add a simple function to record stats per match/player, or
- insert manually with `sqlite3`:

```sql
INSERT INTO player_stats(match_id, player_id, minutes, points, assists)
VALUES (1, 42, 90, 2, 1);
```

Totals appear automatically in **Players score** and **Team member scores**.

---

## 🔧 Customization Tips

- **Top 5 formula**: tweak the `ORDER BY` in `top5_players()` or in the `SELECT` used by it.
- **Archive instead of delete**: add `is_active INTEGER DEFAULT 1` to `teams` and filter lists with `WHERE is_active=1`.
- **WAL mode** (optional performance boost for concurrent reads):
  ```sql
  PRAGMA journal_mode=WAL;
  ```
  Run once via `sqlite3 app.db` or add at startup.

---

## 🧪 Example Flow

1. Add two teams, add 3–5 players per team.  
2. Create a **battle** (finished match), pick rosters for both sides.  
3. (Optional) Insert `player_stats` rows for that match.  
4. Check:
   - **Team list** shows member counts,
   - **Team score** shows points & **Win%**,
   - **Players score** shows totals & **Win%**,
   - **Top 5 players** (if wired into the menu),
   - **Battle detail** shows rosters per side.

---

## 🧰 Troubleshooting

- **FOREIGN KEY constraint failed** on team delete  
  The team is referenced by matches. Use the built-in **Remove Team** flow and confirm with `DELETE MATCHES` to remove dependent matches first.

- **OperationalError: non-deterministic use of strftime() in a CHECK constraint**  
  You had an older `teams` table with `strftime('now')` in a `CHECK`. The included migration replaces that table and recreates views. If you still see errors, remove `app.db` and start again:
  ```bash
  rm -f app.db
  python3 main.py
  ```

- **no such table: ...**  
  Your DB didn’t initialize correctly or you’re pointing at the wrong file. Delete `app.db` and start again.

---

## 📜 License

MIT (or your preferred license). Add a `LICENSE` file if you plan to share.
