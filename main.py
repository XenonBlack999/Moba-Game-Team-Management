#!/usr/bin/env python3
# filename: main.py

# Use the DB-backed functions from database.py
try:
    from database import (
        init_db,                   # ensure schema/views exist
        get_conn,                  # for detail/remove helpers
        # Teams
        add_tm, tm_list, tm_score, tm_detail, rm_tm, tm_member_scores,
        # Players
        add_pl, pl_list, pl_score, top5_players,
        # (Battles exist in database.py; you can add a Battle menu later)
    )
except ImportError as e:
    print("✗ Could not import database module:", e)
    print("Make sure database.py is in the same directory.")
    raise


def resolve_player(con, key):
    """Return player row by numeric id or exact (case-insensitive) full_name."""
    try:
        pid = int(key)
        row = con.execute("SELECT * FROM players WHERE id=?", (pid,)).fetchone()
        return row
    except ValueError:
        row = con.execute(
            "SELECT * FROM players WHERE LOWER(full_name)=LOWER(?)",
            (key.strip(),)
        ).fetchone()
        return row


def player_detail():
    print("\n[Player Detail]")
    key = input("Player ID or Name: ").strip()
    if not key:
        print("✗ Empty input.")
        return
    with get_conn() as con:
        p = resolve_player(con, key)
        if not p:
            print("✗ Player not found.")
            return
        # Grab team name
        t = con.execute("SELECT name FROM teams WHERE id=?", (p["team_id"],)).fetchone()
        team_name = t["name"] if t else "(no team)"
        # Metrics (GP/W/D/L/Win%, Pts/Assists)
        m = con.execute("""
            SELECT gp, wins, draws, losses, win_rate, total_points, total_assists
            FROM v_player_metrics WHERE player_id=?
        """, (p["id"],)).fetchone()

        print(f"\nID: {p['id']}")
        print(f"Name: {p['full_name']}")
        print(f"Team: {team_name}")
        print(f"Jersey: {p['jersey_no'] if p['jersey_no'] is not None else ''}")
        print(f"Position: {p['position'] or ''}")
        print(f"DOB: {p['dob'] or ''}")
        if m:
            wr = "" if m["win_rate"] is None else f"{m['win_rate']:.1f}%"
            print("\n--- Metrics ---")
            print(f"GP: {m['gp']}  W: {m['wins']}  D: {m['draws']}  L: {m['losses']}  Win%: {wr}")
            print(f"Points: {m['total_points']}  Assists: {m['total_assists']}")
        else:
            print("\n(no metrics yet)")


def remove_player():
    print("\n[Remove Player]")
    key = input("Player ID or Name to delete: ").strip()
    if not key:
        print("✗ Empty input.")
        return
    with get_conn() as con:
        p = resolve_player(con, key)
        if not p:
            print("✗ Player not found.")
            return
        confirm = input(f"Type the player name '{p['full_name']}' to confirm: ").strip()
        if confirm != p["full_name"]:
            print("Canceled.")
            return
        con.execute("DELETE FROM players WHERE id=?", (p["id"],))
        con.commit()
        print("✓ Player deleted.")


def team_ma():
    while True:
        print("\n== Team Management ==")
        print("1. Add new Team")
        print("2. Team list")
        print("3. Team score")
        print("4. Team Detail")
        print("5. Remove Team")
        print("6. Back to Main Menu")
        choice = input("Choose your option (1-6): ").strip()

        try:
            if choice == "1":
                add_tm()
            elif choice == "2":
                tm_list()                 # shows member count (names hidden)
            elif choice == "3":
                tm_score()                # standings + Win%
            elif choice == "4":
                tm_detail()
            elif choice == "5":
                rm_tm()
            elif choice == "6":
                print("Going back to main menu…")
                break
            else:
                print("Invalid input. Please enter a number 1-6.")
        except Exception as e:
            print("✗ Error:", e)


def player_ma():
    while True:
        print("\n== Players Management ==")
        print("1. Add new Player")
        print("2. Players list")
        print("3. Players score")
        print("4. Player Details")
        print("5. Remove Player")
        print("6. Back to Main Menu")
        choice = input("Choose your option (1-6): ").strip()

        try:
            if choice == "1":
                add_pl()
            elif choice == "2":
                pl_list()
            elif choice == "3":
                pl_score()        # totals + Win%; use top5_players() if you want top 5 only
            elif choice == "4":
                player_detail()
            elif choice == "5":
                remove_player()
            elif choice == "6":
                print("Going back to main menu…")
                break
            else:
                print("Invalid input. Please enter a number 1-6.")
        except Exception as e:
            print("✗ Error:", e)


def main():
    # Ensure DB schema exists even if database.py wasn’t run directly
    try:
        init_db()
    except Exception as e:
        print("⚠️ init_db() warning:", e)

    while True:
        print("\nWelcome to my Team Management System!")
        print("1. Teams Management")
        print("2. Players Management")
        print("3. Exit")
        choice = input("Choose your option (1-3): ").strip()

        if choice == "1":
            team_ma()
        elif choice == "2":
            player_ma()
        elif choice == "3":
            print("Thanks for your time! Bye.")
            break
        else:
            print("Invalid input. Please enter 1, 2, or 3.")


if __name__ == "__main__":
    main()
