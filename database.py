#!/usr/bin/env python3
# filename: database.py
# Team/Players/Battle manager with SQLite (offline), winrates & top-5 players

import sqlite3
from contextlib import closing
from datetime import datetime

DB_PATH = "app.db"

# --------------------------
# BASE SCHEMA: tables/triggers/indexes (no views here)
# --------------------------
BASE_SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

-- TEAMS (deterministic CHECK only)
CREATE TABLE IF NOT EXISTS teams (
  id           INTEGER PRIMARY KEY,
  name         TEXT NOT NULL UNIQUE,
  city         TEXT,
  founded_year INTEGER,
  created_at   TEXT NOT NULL DEFAULT (datetime('now')),
  updated_at   TEXT NOT NULL DEFAULT (datetime('now')),
  CHECK(founded_year IS NULL OR founded_year BETWEEN 1850 AND 9999)
);

CREATE TRIGGER IF NOT EXISTS trg_teams_updated
AFTER UPDATE ON teams
BEGIN
  UPDATE teams SET updated_at = datetime('now') WHERE id = NEW.id;
END;

-- enforce "no future years" via TRIGGER (OK to use strftime here)
CREATE TRIGGER IF NOT EXISTS teams_year_check_insert
BEFORE INSERT ON teams
WHEN NEW.founded_year IS NOT NULL AND NEW.founded_year > CAST(strftime('%Y','now') AS INTEGER)
BEGIN
  SELECT RAISE(ABORT, 'founded_year cannot be in the future');
END;

CREATE TRIGGER IF NOT EXISTS teams_year_check_update
BEFORE UPDATE ON teams
WHEN NEW.founded_year IS NOT NULL AND NEW.founded_year > CAST(strftime('%Y','now') AS INTEGER)
BEGIN
  SELECT RAISE(ABORT, 'founded_year cannot be in the future');
END;

-- PLAYERS
CREATE TABLE IF NOT EXISTS players (
  id           INTEGER PRIMARY KEY,
  team_id      INTEGER NOT NULL REFERENCES teams(id) ON DELETE CASCADE,
  full_name    TEXT NOT NULL,
  jersey_no    INTEGER CHECK(jersey_no BETWEEN 0 AND 999),
  position     TEXT,
  dob          TEXT, -- 'YYYY-MM-DD'
  created_at   TEXT NOT NULL DEFAULT (datetime('now')),
  updated_at   TEXT NOT NULL DEFAULT (datetime('now')),
  UNIQUE(team_id, jersey_no)
);

CREATE TRIGGER IF NOT EXISTS trg_players_updated
AFTER UPDATE ON players
BEGIN
  UPDATE players SET updated_at = datetime('now') WHERE id = NEW.id;
END;

-- MATCHES (aka battles/games)
CREATE TABLE IF NOT EXISTS matches (
  id            INTEGER PRIMARY KEY,
  match_date    TEXT NOT NULL,  -- 'YYYY-MM-DD HH:MM'
  location      TEXT,
  status        TEXT NOT NULL DEFAULT 'scheduled' CHECK(status IN ('scheduled','finished','canceled')),
  home_team_id  INTEGER NOT NULL REFERENCES teams(id) ON DELETE RESTRICT,
  away_team_id  INTEGER NOT NULL REFERENCES teams(id) ON DELETE RESTRICT,
  home_score    INTEGER NOT NULL DEFAULT 0 CHECK(home_score >= 0),
  away_score    INTEGER NOT NULL DEFAULT 0 CHECK(away_score >= 0),
  CHECK(home_team_id <> away_team_id)
);

-- PLAYER STATS (per match; optional)
CREATE TABLE IF NOT EXISTS player_stats (
  id         INTEGER PRIMARY KEY,
  match_id   INTEGER NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
  player_id  INTEGER NOT NULL REFERENCES players(id) ON DELETE CASCADE,
  minutes    INTEGER CHECK(minutes >= 0),
  points     INTEGER NOT NULL DEFAULT 0 CHECK(points >= 0),
  assists    INTEGER NOT NULL DEFAULT 0 CHECK(assists >= 0),
  cards      INTEGER NOT NULL DEFAULT 0 CHECK(cards >= 0),
  UNIQUE(match_id, player_id)
);

-- BATTLE ROSTER (which players participated per team per match)
CREATE TABLE IF NOT EXISTS battle_roster (
  id        INTEGER PRIMARY KEY,
  match_id  INTEGER NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
  team_id   INTEGER NOT NULL REFERENCES teams(id)   ON DELETE CASCADE,
  player_id INTEGER NOT NULL REFERENCES players(id) ON DELETE CASCADE,
  UNIQUE(match_id, player_id)  -- a player can appear once per match
);

-- INDEXES
CREATE INDEX IF NOT EXISTS idx_players_team  ON players(team_id);
CREATE INDEX IF NOT EXISTS idx_matches_home  ON matches(home_team_id);
CREATE INDEX IF NOT EXISTS idx_matches_away  ON matches(away_team_id);
CREATE INDEX IF NOT EXISTS idx_stats_match   ON player_stats(match_id);
CREATE INDEX IF NOT EXISTS idx_stats_player  ON player_stats(player_id);
CREATE INDEX IF NOT EXISTS idx_roster_match  ON battle_roster(match_id);
CREATE INDEX IF NOT EXISTS idx_roster_team   ON battle_roster(team_id);
"""

# --------------------------
# VIEWS (metrics & standings)
# --------------------------
VIEWS_SQL = """
-- Player totals (points/assists) from player_stats
CREATE VIEW IF NOT EXISTS v_player_totals AS
SELECT
  p.id AS player_id,
  p.full_name,
  t.name AS team_name,
  COALESCE(SUM(ps.points),0)  AS total_points,
  COALESCE(SUM(ps.assists),0) AS total_assists
FROM players p
LEFT JOIN player_stats ps ON ps.player_id = p.id
LEFT JOIN teams t        ON t.id = p.team_id
GROUP BY p.id;

-- Team standings (classic)
CREATE VIEW IF NOT EXISTS v_team_standings AS
WITH each_team_match AS (
  SELECT id AS match_id, home_team_id AS team_id,
         home_score AS scored, away_score AS conceded, status
  FROM matches
  UNION ALL
  SELECT id, away_team_id, away_score, home_score, status
  FROM matches
)
SELECT
  tm.team_id,
  te.name AS team_name,
  SUM(CASE WHEN tm.status='finished' AND tm.scored > tm.conceded THEN 1 ELSE 0 END) AS wins,
  SUM(CASE WHEN tm.status='finished' AND tm.scored = tm.conceded THEN 1 ELSE 0 END) AS draws,
  SUM(CASE WHEN tm.status='finished' AND tm.scored < tm.conceded THEN 1 ELSE 0 END) AS losses,
  SUM(CASE WHEN tm.status='finished' THEN tm.scored   ELSE 0 END) AS goals_for,
  SUM(CASE WHEN tm.status='finished' THEN tm.conceded ELSE 0 END) AS goals_against,
  SUM(CASE WHEN tm.status='finished' AND tm.scored > tm.conceded THEN 3
           WHEN tm.status='finished' AND tm.scored = tm.conceded THEN 1
           ELSE 0 END) AS points
FROM each_team_match tm
JOIN teams te ON te.id = tm.team_id
GROUP BY tm.team_id
ORDER BY points DESC, (goals_for - goals_against) DESC, team_name;

-- Team metrics (GP, GD, Win%)
CREATE VIEW IF NOT EXISTS v_team_metrics AS
WITH each_team_match AS (
  SELECT id AS match_id, home_team_id AS team_id,
         home_score AS scored, away_score AS conceded, status
  FROM matches
  UNION ALL
  SELECT id, away_team_id, away_score, home_score, status
  FROM matches
)
SELECT
  tm.team_id,
  te.name AS team_name,
  SUM(CASE WHEN tm.status='finished' THEN 1 ELSE 0 END) AS gp,
  SUM(CASE WHEN tm.status='finished' AND tm.scored > tm.conceded THEN 1 ELSE 0 END) AS wins,
  SUM(CASE WHEN tm.status='finished' AND tm.scored = tm.conceded THEN 1 ELSE 0 END) AS draws,
  SUM(CASE WHEN tm.status='finished' AND tm.scored < tm.conceded THEN 1 ELSE 0 END) AS losses,
  SUM(CASE WHEN tm.status='finished' THEN tm.scored   ELSE 0 END) AS goals_for,
  SUM(CASE WHEN tm.status='finished' THEN tm.conceded ELSE 0 END) AS goals_against,
  (SUM(CASE WHEN tm.status='finished' THEN tm.scored   ELSE 0 END) -
   SUM(CASE WHEN tm.status='finished' THEN tm.conceded ELSE 0 END)) AS goal_diff,
  SUM(CASE WHEN tm.status='finished' AND tm.scored > tm.conceded THEN 3
           WHEN tm.status='finished' AND tm.scored = tm.conceded THEN 1
           ELSE 0 END) AS points,
  CASE
    WHEN SUM(CASE WHEN tm.status='finished' THEN 1 ELSE 0 END) > 0
    THEN ROUND(
      100.0 * SUM(CASE WHEN tm.status='finished' AND tm.scored > tm.conceded THEN 1 ELSE 0 END)
      / SUM(CASE WHEN tm.status='finished' THEN 1 ELSE 0 END), 1)
    ELSE NULL
  END AS win_rate
FROM each_team_match tm
JOIN teams te ON te.id = tm.team_id
GROUP BY tm.team_id;

-- Player metrics (GP, W/D/L, Win%, and totals)
CREATE VIEW IF NOT EXISTS v_player_metrics AS
WITH roster AS (
  SELECT br.player_id, br.team_id, m.id AS match_id, m.status,
         m.home_team_id, m.away_team_id, m.home_score, m.away_score
  FROM battle_roster br
  JOIN matches m ON m.id = br.match_id
)
, agg AS (
  SELECT
    r.player_id,
    SUM(CASE WHEN r.status='finished' THEN 1 ELSE 0 END) AS gp,
    SUM(CASE WHEN r.status='finished' AND (
                (r.team_id = r.home_team_id AND r.home_score > r.away_score) OR
                (r.team_id = r.away_team_id AND r.away_score > r.home_score)
              ) THEN 1 ELSE 0 END) AS wins,
    SUM(CASE WHEN r.status='finished' AND r.home_score = r.away_score THEN 1 ELSE 0 END) AS draws,
    SUM(CASE WHEN r.status='finished' AND (
                (r.team_id = r.home_team_id AND r.home_score < r.away_score) OR
                (r.team_id = r.away_team_id AND r.away_score < r.home_score)
              ) THEN 1 ELSE 0 END) AS losses
  FROM roster r
  GROUP BY r.player_id
)
SELECT
  p.id AS player_id,
  p.full_name,
  t.name AS team_name,
  COALESCE(a.gp, 0)    AS gp,
  COALESCE(a.wins, 0)  AS wins,
  COALESCE(a.draws, 0) AS draws,
  COALESCE(a.losses,0) AS losses,
  CASE WHEN COALESCE(a.gp,0) > 0
       THEN ROUND(100.0 * a.wins / a.gp, 1)
       ELSE NULL
  END AS win_rate,
  COALESCE(pt.total_points, 0)  AS total_points,
  COALESCE(pt.total_assists, 0) AS total_assists
FROM players p
LEFT JOIN teams t ON t.id = p.team_id
LEFT JOIN agg a   ON a.player_id = p.id
LEFT JOIN v_player_totals pt ON pt.player_id = p.id;
"""

# --------------------------
# DB helpers & migration
# --------------------------
def get_conn():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON;")
    return con

def drop_views(con):
    con.executescript("""
        DROP VIEW IF EXISTS v_player_metrics;
        DROP VIEW IF EXISTS v_team_metrics;
        DROP VIEW IF EXISTS v_team_standings;
        DROP VIEW IF EXISTS v_player_totals;
    """)

def recreate_views(con):
    drop_views(con)
    con.executescript(VIEWS_SQL)

def migrate_if_needed():
    """
    Swap out old 'teams' table if it used non-deterministic strftime() in a CHECK.
    Drops views first to avoid dependency errors, then recreates them afterwards.
    """
    with closing(get_conn()) as con:
        row = con.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='teams'"
        ).fetchone()
        table_sql = (row["sql"] or "") if row else ""
        if row and "strftime" in table_sql.lower():  # bad CHECK detected
            print("[migrate] Found non-deterministic CHECK on teams; migrating…")
            drop_views(con)
            con.executescript("""
                BEGIN;
                CREATE TABLE teams_new (
                  id           INTEGER PRIMARY KEY,
                  name         TEXT NOT NULL UNIQUE,
                  city         TEXT,
                  founded_year INTEGER,
                  created_at   TEXT NOT NULL DEFAULT (datetime('now')),
                  updated_at   TEXT NOT NULL DEFAULT (datetime('now')),
                  CHECK(founded_year IS NULL OR founded_year BETWEEN 1850 AND 9999)
                );
                INSERT INTO teams_new (id, name, city, founded_year, created_at, updated_at)
                SELECT id, name, city, founded_year, created_at, updated_at
                FROM teams;
                DROP TABLE teams;
                ALTER TABLE teams_new RENAME TO teams;

                -- Recreate triggers lost with the old table
                CREATE TRIGGER IF NOT EXISTS trg_teams_updated
                AFTER UPDATE ON teams
                BEGIN
                  UPDATE teams SET updated_at = datetime('now') WHERE id = NEW.id;
                END;

                CREATE TRIGGER IF NOT EXISTS teams_year_check_insert
                BEFORE INSERT ON teams
                WHEN NEW.founded_year IS NOT NULL AND NEW.founded_year > CAST(strftime('%Y','now') AS INTEGER)
                BEGIN
                  SELECT RAISE(ABORT, 'founded_year cannot be in the future');
                END;

                CREATE TRIGGER IF NOT EXISTS teams_year_check_update
                BEFORE UPDATE ON teams
                WHEN NEW.founded_year IS NOT NULL AND NEW.founded_year > CAST(strftime('%Y','now') AS INTEGER)
                BEGIN
                  SELECT RAISE(ABORT, 'founded_year cannot be in the future');
                END;
                COMMIT;
            """)
            recreate_views(con)
            con.commit()
            print("[migrate] Migration complete.")

def init_db():
    with closing(get_conn()) as con:
        con.executescript(BASE_SCHEMA_SQL)  # ensure base tables exist
        con.commit()
    migrate_if_needed()                     # migrate old teams if needed (drops views inside)
    with closing(get_conn()) as con:
        recreate_views(con)                 # ensure views (latest definition)
        con.commit()

# --------------------------
# Input helpers
# --------------------------
def ask(prompt, allow_empty=False):
    while True:
        s = input(prompt).strip()
        if s or allow_empty:
            return s
        print("Input cannot be empty.")

def ask_int(prompt, minv=None, maxv=None, allow_empty=False):
    while True:
        s = input(prompt).strip()
        if allow_empty and s == "":
            return None
        try:
            n = int(s)
            if (minv is not None and n < minv) or (maxv is not None and n > maxv):
                lim = []
                if minv is not None: lim.append(f"≥ {minv}")
                if maxv is not None: lim.append(f"≤ {maxv}")
                print("Enter an integer " + " and ".join(lim) + ".")
                continue
            return n
        except ValueError:
            print("Enter a valid integer.")

# --------------------------
# TEAM FUNCTIONS
# --------------------------
def add_tm():
    print("\n[Add Team]")
    name = ask("Team name: ")
    city = ask("City (optional): ", allow_empty=True)
    current_year = datetime.now().year
    founded_year = ask_int(f"Founded year (1850–{current_year}, optional): ",
                           minv=1850, maxv=current_year, allow_empty=True)
    with closing(get_conn()) as con:
        try:
            con.execute(
                "INSERT INTO teams(name, city, founded_year) VALUES (?, ?, ?)",
                (name, city if city else None, founded_year)
            )
            con.commit()
            print("✓ Team added.")
        except sqlite3.IntegrityError as e:
            print(f"✗ Failed: {e}")

def tm_list():
    print("\n[Team List]")
    with closing(get_conn()) as con:
        rows = con.execute(
            """
            SELECT
              t.id,
              t.name,
              COALESCE(t.city,'')         AS city,
              COALESCE(t.founded_year,'') AS y,
              COUNT(p.id)                 AS members
            FROM teams t
            LEFT JOIN players p ON p.team_id = t.id
            GROUP BY t.id, t.name, t.city, t.founded_year
            ORDER BY t.name
            """
        ).fetchall()
        if not rows:
            print("(no teams yet)")
            return
        print(f"{'ID':>3}  {'Team':<24}  {'City':<18}  {'Founded':<7} {'Members':>8}")
        print("-"*70)
        for r in rows:
            print(f"{r['id']:>3}  {r['name']:<24}  {r['city']:<18}  {str(r['y']):<7} {r['members']:>8}")

def _resolve_team(con, key):
    try:
        tid = int(key)
        return con.execute("SELECT * FROM teams WHERE id=?", (tid,)).fetchone()
    except ValueError:
        return con.execute("SELECT * FROM teams WHERE LOWER(name)=LOWER(?)", (key,)).fetchone()

def tm_detail():
    print("\n[Team Detail]")
    key = ask("Team ID or Name: ")
    with closing(get_conn()) as con:
        team = _resolve_team(con, key)
        if not team:
            print("✗ Team not found.")
            return
        cnt_players = con.execute("SELECT COUNT(*) FROM players WHERE team_id=?", (team["id"],)).fetchone()[0]
        print(f"\nID: {team['id']}\nName: {team['name']}\nCity: {team['city']}\nFounded: {team['founded_year']}\nPlayers: {cnt_players}")
        print("\nPlayers:")
        rows = con.execute(
            "SELECT id, full_name, jersey_no, COALESCE(position,'') AS pos FROM players WHERE team_id=? ORDER BY jersey_no, full_name",
            (team["id"],)
        ).fetchall()
        if not rows:
            print("  (none)")
        else:
            for r in rows:
                j = "" if r["jersey_no"] is None else f"#{r['jersey_no']}"
                print(f"  {j:<4} {r['full_name']}  [{r['pos']}]")

def rm_tm():
    print("\n[Remove Team]")
    key = ask("Team ID or Name to delete: ")
    with closing(get_conn()) as con:
        team = _resolve_team(con, key)
        if not team:
            print("✗ Team not found.")
            return

        tid, tname = team["id"], team["name"]

        # Count dependencies
        players_count = con.execute(
            "SELECT COUNT(*) FROM players WHERE team_id=?", (tid,)
        ).fetchone()[0]
        matches_count = con.execute(
            "SELECT COUNT(*) FROM matches WHERE home_team_id=? OR away_team_id=?", (tid, tid)
        ).fetchone()[0]

        print(f"\nTeam: {tname} (id {tid})")
        print(f"Players: {players_count}")
        print(f"Matches referencing this team: {matches_count}")

        confirm = ask(f"\nType the team name '{tname}' to confirm: ")
        if confirm != tname:
            print("Canceled.")
            return

        if matches_count > 0:
            extra = ask("This team has matches. Type 'DELETE MATCHES' to delete the team "
                        "AND ALL its matches (player stats/rosters for those matches will be removed), "
                        "or press Enter to cancel: ", allow_empty=True)
            if (extra or "").strip().upper() != "DELETE MATCHES":
                print("Canceled.")
                return
            try:
                con.execute("BEGIN")
                # Delete all matches that reference the team (this cascades to player_stats and roster by match_id)
                con.execute("DELETE FROM matches WHERE home_team_id=? OR away_team_id=?", (tid, tid))
                # Now it’s safe to delete the team (players will cascade)
                con.execute("DELETE FROM teams WHERE id=?", (tid,))
                con.commit()
                print("✓ Team, its players, matches, and related stats/rosters removed.")
            except sqlite3.IntegrityError as e:
                con.rollback()
                print(f"✗ Delete failed: {e}")
        else:
            # No matches reference the team: simple delete
            try:
                con.execute("DELETE FROM teams WHERE id=?", (tid,))
                con.commit()
                print("✓ Team deleted (players removed via cascade).")
            except sqlite3.IntegrityError as e:
                print(f"✗ Delete failed: {e}")


def tm_score():
    print("\n[Team Metrics (Standings + Win%)]")
    with closing(get_conn()) as con:
        rows = con.execute("""
            SELECT team_name, gp, wins, draws, losses, goals_for, goals_against, goal_diff, points, win_rate
            FROM v_team_metrics
            ORDER BY points DESC, goal_diff DESC, team_name
        """).fetchall()
        if not rows:
            print("(no finished matches recorded yet)")
            return
        print(f"{'Team':<24} {'GP':>2} {'W':>2} {'D':>2} {'L':>2} {'GF':>3} {'GA':>3} {'GD':>3} {'Pts':>4} {'Win%':>6}")
        print("-"*70)
        for r in rows:
            wr = "" if r['win_rate'] is None else f"{r['win_rate']:.1f}"
            print(f"{r['team_name']:<24} {r['gp']:>2} {r['wins']:>2} {r['draws']:>2} {r['losses']:>2} "
                  f"{r['goals_for']:>3} {r['goals_against']:>3} {r['goal_diff']:>3} {r['points']:>4} {wr:>6}")

def tm_member_scores():
    print("\n[Team Member Scores]")
    key = ask("Team ID or Name: ")
    with closing(get_conn()) as con:
        team = _resolve_team(con, key)
        if not team:
            print("✗ Team not found.")
            return
        rows = con.execute("""
            SELECT p.full_name, COALESCE(pt.total_points,0) AS pts, COALESCE(pt.total_assists,0) AS ast
            FROM players p
            LEFT JOIN v_player_totals pt ON pt.player_id = p.id
            WHERE p.team_id=?
            ORDER BY pts DESC, ast DESC, p.full_name
        """, (team["id"],)).fetchall()
        print(f"Team: {team['name']}\n")
        if not rows:
            print("(no players)")
            return
        print(f"{'Player':<24} {'Pts':>5} {'Ast':>5}")
        print("-"*40)
        for r in rows:
            print(f"{r['full_name']:<24} {r['pts']:>5} {r['ast']:>5}")

# --------------------------
# PLAYER FUNCTIONS
# --------------------------
def add_pl():
    print("\n[Add Player]")
    with closing(get_conn()) as con:
        tm_rows = con.execute("SELECT id, name FROM teams ORDER BY name").fetchall()
        if not tm_rows:
            print("✗ No teams. Add a team first.")
            return
        print("Teams:")
        for r in tm_rows:
            print(f"  {r['id']:>3} - {r['name']}")
        team_id = ask_int("Team ID: ")
        ok = con.execute("SELECT 1 FROM teams WHERE id=?", (team_id,)).fetchone()
        if not ok:
            print("✗ Invalid team ID.")
            return
        full_name = ask("Full name: ")
        jersey_no = ask_int("Jersey number (0-999, optional): ", minv=0, maxv=999, allow_empty=True)
        position = ask("Position (optional): ", allow_empty=True)
        dob = ask("DOB YYYY-MM-DD (optional): ", allow_empty=True)
        try:
            con.execute(
                "INSERT INTO players(team_id, full_name, jersey_no, position, dob) VALUES (?, ?, ?, ?, ?)",
                (team_id, full_name, jersey_no, position or None, dob or None)
            )
            con.commit()
            print("✓ Player added.")
        except sqlite3.IntegrityError as e:
            print(f"✗ Failed: {e}")

def pl_list():
    print("\n[Players List]")
    flt = ask("Filter by Team ID (blank = all): ", allow_empty=True)
    q = """
        SELECT p.id, p.full_name, p.jersey_no, COALESCE(p.position,'') AS pos, t.name AS team
        FROM players p JOIN teams t ON t.id=p.team_id
    """
    params = ()
    if flt.strip():
        q += " WHERE p.team_id=?"
        params = (int(flt),)
    q += " ORDER BY t.name, p.jersey_no, p.full_name"
    with closing(get_conn()) as con:
        rows = con.execute(q, params).fetchall()
        if not rows:
            print("(no players)")
            return
        print(f"{'ID':>3}  {'Player':<24} {'#':>3} {'Pos':<6} Team")
        print("-"*60)
        for r in rows:
            j = "" if r["jersey_no"] is None else str(r["jersey_no"])
            print(f"{r['id']:>3}  {r['full_name']:<24} {j:>3} {r['pos']:<6} {r['team']}")

def pl_score():
    print("\n[Player Scores + WinRate]")
    with closing(get_conn()) as con:
        rows = con.execute("""
            SELECT full_name, team_name, gp, wins, draws, losses, win_rate, total_points, total_assists
            FROM v_player_metrics
            ORDER BY total_points DESC, total_assists DESC, COALESCE(win_rate,0) DESC, gp DESC, full_name
        """).fetchall()
        if not rows:
            print("(no player data yet)")
            return
        print(f"{'Player':<24} {'Team':<18} {'GP':>2} {'W':>2} {'D':>2} {'L':>2} {'Win%':>6} {'Pts':>5} {'Ast':>5}")
        print("-"*90)
        for r in rows:
            wr = "" if r['win_rate'] is None else f"{r['win_rate']:.1f}"
            print(f"{r['full_name']:<24} {r['team_name']:<18} {r['gp']:>2} {r['wins']:>2} {r['draws']:>2} {r['losses']:>2} "
                  f"{wr:>6} {r['total_points']:>5} {r['total_assists']:>5}")

def top5_players():
    print("\n[Top 5 Players]")
    with closing(get_conn()) as con:
        rows = con.execute("""
            SELECT full_name, team_name, gp, wins, draws, losses, win_rate, total_points, total_assists
            FROM v_player_metrics
            ORDER BY total_points DESC, total_assists DESC, COALESCE(win_rate,0) DESC, gp DESC, full_name
            LIMIT 5
        """).fetchall()
        if not rows:
            print("(no player data)")
            return
        print(f"{'Player':<24} {'Team':<18} {'GP':>2} {'W':>2} {'D':>2} {'L':>2} {'Win%':>6} {'Pts':>5} {'Ast':>5}")
        print("-"*90)
        for r in rows:
            wr = "" if r['win_rate'] is None else f"{r['win_rate']:.1f}"
            print(f"{r['full_name']:<24} {r['team_name']:<18} {r['gp']:>2} {r['wins']:>2} {r['draws']:>2} {r['losses']:>2} "
                  f"{wr:>6} {r['total_points']:>5} {r['total_assists']:>5}")

# --------------------------
# BATTLE (MATCH) FUNCTIONS
# --------------------------
def _select_team(con, prompt="Team ID: "):
    teams = con.execute("SELECT id, name FROM teams ORDER BY name").fetchall()
    if not teams:
        print("✗ No teams. Add a team first.")
        return None
    print("Teams:")
    for t in teams:
        print(f"  {t['id']:>3} - {t['name']}")
    tid = ask_int(prompt)
    ok = con.execute("SELECT 1 FROM teams WHERE id=?", (tid,)).fetchone()
    if not ok:
        print("✗ Invalid team ID.")
        return None
    return tid

def _pick_players_for_team(con, team_id):
    players = con.execute(
        "SELECT id, full_name, COALESCE(jersey_no,'') AS j FROM players WHERE team_id=? ORDER BY jersey_no, full_name",
        (team_id,)
    ).fetchall()
    if not players:
        print("  (no players in this team)")
        return []
    print("  Players:")
    for p in players:
        j = "" if p["j"] == "" else f"#{p['j']} "
        print(f"   - {p['id']:>3}: {j}{p['full_name']}")
    raw = ask("  Enter player IDs comma-separated (blank = none): ", allow_empty=True)
    if not raw:
        return []
    try:
        ids = [int(x) for x in raw.replace(" ", "").split(",") if x]
    except ValueError:
        print("  ✗ Invalid list. Skipping.")
        return []
    if not ids:
        return []
    placeholders = ",".join("?" * len(ids))
    valid = con.execute(
        f"SELECT id FROM players WHERE team_id=? AND id IN ({placeholders})",
        (team_id, *ids)
    ).fetchall()
    valid_ids = [r["id"] for r in valid]
    missing = set(ids) - set(valid_ids)
    if missing:
        print(f"  ! Ignored non-team IDs: {sorted(missing)}")
    return valid_ids

def add_battle():
    print("\n[Create Battle]")
    with closing(get_conn()) as con:
        home_id = _select_team(con, "Home team ID: ")
        if home_id is None: return
        away_id = _select_team(con, "Away team ID: ")
        if away_id is None: return
        if home_id == away_id:
            print("✗ Home and away teams must be different.")
            return

        date_str = ask("Match date 'YYYY-MM-DD HH:MM' (blank = now): ", allow_empty=True)
        if not date_str:
            date_str = datetime.now().strftime("%Y-%m-%d %H:%M")
        location = ask("Location (optional): ", allow_empty=True)
        hs = ask_int("Home score: ", minv=0)
        as_ = ask_int("Away score: ", minv=0)

        cur = con.execute(
            "INSERT INTO matches(match_date, location, status, home_team_id, away_team_id, home_score, away_score) "
            "VALUES (?, ?, 'finished', ?, ?, ?, ?)",
            (date_str, location or None, home_id, away_id, hs, as_)
        )
        match_id = cur.lastrowid

        print("\nSelect HOME roster:")
        home_players = _pick_players_for_team(con, home_id)
        print("\nSelect AWAY roster:")
        away_players = _pick_players_for_team(con, away_id)

        for pid in home_players:
            con.execute(
                "INSERT OR IGNORE INTO battle_roster(match_id, team_id, player_id) VALUES (?, ?, ?)",
                (match_id, home_id, pid)
            )
        for pid in away_players:
            con.execute(
                "INSERT OR IGNORE INTO battle_roster(match_id, team_id, player_id) VALUES (?, ?, ?)",
                (match_id, away_id, pid)
            )

        con.commit()
        print(f"✓ Battle created (match #{match_id}).")

def list_battles():
    print("\n[Battles]")
    with closing(get_conn()) as con:
        rows = con.execute("""
            SELECT m.id, m.match_date, m.status,
                   ht.name AS home, at.name AS away,
                   m.home_score, m.away_score, COALESCE(m.location,'') AS loc,
                   (SELECT COUNT(*) FROM battle_roster br WHERE br.match_id=m.id AND br.team_id=m.home_team_id) AS home_cnt,
                   (SELECT COUNT(*) FROM battle_roster br WHERE br.match_id=m.id AND br.team_id=m.away_team_id) AS away_cnt
            FROM matches m
            JOIN teams ht ON ht.id = m.home_team_id
            JOIN teams at ON at.id = m.away_team_id
            ORDER BY m.match_date DESC, m.id DESC
        """).fetchall()
        if not rows:
            print("(no battles yet)")
            return
        print(f"{'ID':>3}  {'Date':<16} {'Status':<9}  {'Home (cnt)':<22} vs {'Away (cnt)':<22}  {'Score':<7}  Loc")
        print("-"*110)
        for r in rows:
            sc = f"{r['home_score']}-{r['away_score']}"
            home_lbl = f"{r['home']} ({r['home_cnt']})"
            away_lbl = f"{r['away']} ({r['away_cnt']})"
            print(f"{r['id']:>3}  {r['match_date']:<16} {r['status']:<9}  {home_lbl:<22} vs {away_lbl:<22}  {sc:<7}  {r['loc']}")

def battle_detail():
    print("\n[Battle Detail]")
    mid = ask_int("Match ID: ")
    with closing(get_conn()) as con:
        m = con.execute("""
            SELECT m.*, ht.name AS home, at.name AS away
            FROM matches m
            JOIN teams ht ON ht.id=m.home_team_id
            JOIN teams at ON at.id=m.away_team_id
            WHERE m.id=?
        """, (mid,)).fetchone()
        if not m:
            print("✗ Match not found.")
            return
        print(f"\nMatch #{m['id']}  {m['match_date']}  {m['status']}")
        print(f"{m['home']} {m['home_score']} - {m['away_score']} {m['away']}")
        print(f"Location: {m['location']}\n")

        def roster(team_id, team_name):
            rows = con.execute("""
                SELECT p.id, p.full_name, COALESCE(p.jersey_no,'') AS j
                FROM battle_roster br
                JOIN players p ON p.id=br.player_id
                WHERE br.match_id=? AND br.team_id=?
                ORDER BY p.jersey_no, p.full_name
            """, (mid, team_id)).fetchall()
            print(f"{team_name} roster:")
            if not rows:
                print("  (none)")
            else:
                for r in rows:
                    jj = "" if r["j"] == "" else f"#{r['j']} "
                    print(f"  - {jj}{r['full_name']} (id:{r['id']})")
            print()

        roster(m["home_team_id"], m["home"])
        roster(m["away_team_id"], m["away"])

