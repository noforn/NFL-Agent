import sqlite3
import requests
from datetime import datetime
import os
from typing import Optional, Any, Dict

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "database/nfl.db")

# Do not hardcode secrets in source. Set in your shell:
#   export SPORTRADAR_API_KEY="..."
API_KEY = os.getenv("SPORTRADAR_API_KEY", "").strip()

def api_call(url: str, *, timeout_s: int = 30) -> Optional[Dict[str, Any]]:
    """Make an API call with basic error handling + useful diagnostics."""
    if not API_KEY:
        print("[CONFIG ERROR] Missing SPORTRADAR_API_KEY environment variable.")
        print("  Example: export SPORTRADAR_API_KEY='your_key_here'")
        return None

    headers = {"accept": "application/json", "x-api-key": API_KEY}
    try:
        response = requests.get(url, headers=headers, timeout=timeout_s)
    except requests.RequestException as e:
        print(f"[API ERROR] Request failed for {url}: {e}")
        return None

    if response.status_code == 200:
        try:
            return response.json()
        except Exception as e:
            print(f"[API ERROR] Failed to parse JSON for {url}: {e}")
            print(f"  response_head={response.text[:300]!r}")
            return None

    # Surface what the current code was hiding (this is why sync can appear to 'do nothing').
    print(f"[API ERROR] {response.status_code} for {url}")
    body_head = (response.text or "").strip().replace("\n", " ")
    if body_head:
        print(f"  response_head={body_head[:300]!r}")
    if response.status_code == 403:
        print("  Hint: 403 'Authentication Error' usually means the API key is invalid/expired,")
        print("        not enabled for this endpoint, or restricted by plan/IP.")
    return None

def sync_teams():
    """Sync all NFL teams"""
    print("Syncing teams...")
    data = api_call("https://api.sportradar.com/nfl/official/trial/v7/en/league/hierarchy.json")
    if not data:
        return
    
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    for conference in data.get('conferences', []):
        for division in conference.get('divisions', []):
            for team in division.get('teams', []):
                cursor.execute('''
                INSERT OR REPLACE INTO teams (team_id, name, market, alias, conference, division)
                VALUES (?, ?, ?, ?, ?, ?)
                ''', (
                    team['id'],
                    team['name'],
                    team['market'],
                    team['alias'],
                    conference['alias'],
                    division['alias']
                ))
    
    conn.commit()
    conn.close()
    print(f"Synced {cursor.rowcount} teams")

def sync_players():
    """Sync all players from all teams"""
    import time
    print("Syncing players...")
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    cursor.execute("SELECT team_id, market, name FROM teams")
    teams = cursor.fetchall()
    
    total_players = 0
    for (team_id, market, name) in teams:
        print(f"  Syncing {market} {name}...", end=' ')
        data = api_call(f"https://api.sportradar.com/nfl/official/trial/v7/en/teams/{team_id}/full_roster.json")
        if not data:
            print("FAILED")
            time.sleep(1)  # Add delay even on failure
            continue
        
        player_count = 0
        for player in data.get('players', []):
            try:
                cursor.execute('''
                INSERT OR REPLACE INTO players (player_id, name, team_id, position, jersey)
                VALUES (?, ?, ?, ?, ?)
                ''', (
                    player['id'],
                    player['name'],
                    team_id,
                    player.get('position', ''),
                    player.get('jersey', '')
                ))
                player_count += 1
            except Exception as e:
                print(f"\n  Error inserting {player.get('name')}: {e}")
        
        total_players += player_count
        print(f"{player_count} players")
        conn.commit()  # Commit after each team to avoid losing data
        time.sleep(1)  # Add delay between API calls to avoid rate limits
    
    conn.close()
    print(f"Synced {total_players} total players")

def sync_current_week(fetch_all_stats=True):
    """Sync current week games and detailed statistics
    
    Args:
        fetch_all_stats: If True, fetch detailed statistics for all games (closed, in-progress, scheduled).
                        If False, only fetch statistics for closed games (default: True)
    """
    print("Syncing current week games...")
    data = api_call("https://api.sportradar.com/nfl/official/trial/v7/en/games/current_week/schedule.json")
    if not data:
        return
    
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    closed_games = []
    all_games = []
    for game in data['week']['games']:
        cursor.execute('''
        INSERT OR REPLACE INTO games 
        (game_id, scheduled, status, week, season_year, home_team_id, away_team_id, home_score, away_score)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            game['id'],
            game['scheduled'],
            game['status'],
            data['week']['sequence'],
            data['year'],
            game['home']['id'],
            game['away']['id'],
            game.get('scoring', {}).get('home_points', 0),
            game.get('scoring', {}).get('away_points', 0)
        ))
        
        all_games.append(game['id'])
        # Track closed games
        if game['status'] == 'closed':
            closed_games.append(game['id'])
    
    conn.commit()
    conn.close()
    
    # Sync detailed game statistics
    games_to_sync = all_games if fetch_all_stats else closed_games
    print(f"Fetching detailed statistics for {len(games_to_sync)} games...")
    
    for game_id in games_to_sync:
        sync_game_stats(game_id)
    
    print(f"Synced current week: {len(all_games)} total games, {len(closed_games)} closed, {len(games_to_sync)} with detailed statistics")

def sync_week(week: int, year: int = 2025, season_type: str = "REG", fetch_all_stats: bool = True):
    """Sync a specific week by pulling the season schedule then filtering to that week.

    This avoids relying on the 'current_week' endpoint (which changes over time) and makes
    `python sync_nfl_data.py week 14` actually mean Week 14.
    """
    print(f"Syncing Week {week} games for {year} {season_type}...")
    data = api_call(f"https://api.sportradar.com/nfl/official/trial/v7/en/games/{year}/{season_type}/schedule.json")
    if not data:
        return

    target_week = None
    for w in data.get("weeks", []):
        if int(w.get("sequence", -1)) == int(week):
            target_week = w
            break

    if not target_week:
        print(f"  No week={week} found in schedule for {year} {season_type}.")
        return

    games = target_week.get("games", []) or []
    if not games:
        print(f"  Week {week} has 0 games in schedule payload.")
        return

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    closed_games = []
    all_games = []
    for game in games:
        cursor.execute(
            '''
            INSERT OR REPLACE INTO games
            (game_id, scheduled, status, week, season_year, home_team_id, away_team_id, home_score, away_score)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''',
            (
                game["id"],
                game.get("scheduled"),
                game.get("status"),
                int(week),
                int(year),
                game["home"]["id"],
                game["away"]["id"],
                game.get("scoring", {}).get("home_points", 0),
                game.get("scoring", {}).get("away_points", 0),
            ),
        )

        all_games.append(game["id"])
        if game.get("status") == "closed":
            closed_games.append(game["id"])

    conn.commit()
    conn.close()

    games_to_sync = all_games if fetch_all_stats else closed_games
    print(f"Fetching detailed statistics for {len(games_to_sync)} games...")
    for game_id in games_to_sync:
        sync_game_stats(game_id)

    print(
        f"Synced Week {week}: {len(all_games)} total games, {len(closed_games)} closed, "
        f"{len(games_to_sync)} with detailed statistics"
    )

def sync_season_schedule(year, season_type='REG'):
    """Sync full season schedule
    
    Args:
        year: Season year (e.g., 2024)
        season_type: 'PRE' (preseason), 'REG' (regular season), or 'PST' (postseason)
    """
    print(f"Syncing {year} {season_type} season schedule...")
    data = api_call(f"https://api.sportradar.com/nfl/official/trial/v7/en/games/{year}/{season_type}/schedule.json")
    if not data:
        return
    
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    for week in data.get('weeks', []):
        for game in week.get('games', []):
            cursor.execute('''
            INSERT OR REPLACE INTO games 
            (game_id, scheduled, status, week, season_year, home_team_id, away_team_id, home_score, away_score)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                game['id'],
                game['scheduled'],
                game['status'],
                week['sequence'],
                year,
                game['home']['id'],
                game['away']['id'],
                game.get('scoring', {}).get('home_points', 0),
                game.get('scoring', {}).get('away_points', 0)
            ))
    
    conn.commit()
    conn.close()
    print(f"Synced {year} {season_type} season schedule")

def sync_all_closed_games():
    """Sync stats for all closed games that don't have stats yet"""
    print("Syncing stats for all closed games...")
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    # Find all closed games
    cursor.execute('''
        SELECT DISTINCT g.game_id 
        FROM games g
        WHERE g.status = 'closed'
        AND NOT EXISTS (
            SELECT 1 FROM player_stats ps 
            WHERE ps.game_id = g.game_id
        )
        ORDER BY g.scheduled DESC
    ''')
    
    games = cursor.fetchall()
    conn.close()
    
    print(f"Found {len(games)} closed games without stats")
    for (game_id,) in games:
        sync_game_stats(game_id)
    
    print(f"Completed syncing {len(games)} games")

def update_closed_games():
    """Update stats for all games marked as closed (useful for refreshing data)"""
    print("Updating stats for all closed games...")
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    cursor.execute('SELECT game_id FROM games WHERE status = "closed" ORDER BY scheduled DESC')
    games = cursor.fetchall()
    conn.close()
    
    print(f"Found {len(games)} closed games to update")
    for (game_id,) in games:
        sync_game_stats(game_id)
    
    print(f"Completed updating {len(games)} games")

def sync_game_stats(game_id):
    """Sync detailed game statistics for a specific game
    
    Fetches comprehensive game statistics from SportRadar API including:
    - Individual player performance (receiving, rushing, passing)
    - Team statistics and totals
    - Game flow and scoring details
    """
    import time
    print(f"Fetching detailed game statistics for {game_id[:8]}...")
    data = api_call(f"https://api.sportradar.com/nfl/official/trial/v7/en/games/{game_id}/statistics.json")
    if not data:
        print(f"  No data returned for game {game_id[:8]}")
        return
    
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    player_count = 0
    for team_key in ['home', 'away']:
        if 'statistics' not in data or team_key not in data['statistics']:
            continue
        
        team_id = data['statistics'][team_key]['id']
        stats = data['statistics'][team_key]
        
        # Receiving stats
        if 'receiving' in stats and 'players' in stats['receiving']:
            for player in stats['receiving']['players']:
                cursor.execute('''
                INSERT INTO player_stats 
                (game_id, player_id, team_id, 
                 receptions, receiving_yards, receiving_tds, receiving_targets,
                 receiving_avg_yards, receiving_longest, receiving_longest_td,
                 receiving_air_yards, receiving_yards_after_catch, receiving_yards_after_contact,
                 receiving_first_downs, receiving_broken_tackles, receiving_dropped_passes,
                 receiving_catchable_passes, receiving_redzone_targets)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(game_id, player_id) DO UPDATE SET
                    receptions = excluded.receptions,
                    receiving_yards = excluded.receiving_yards,
                    receiving_tds = excluded.receiving_tds,
                    receiving_targets = excluded.receiving_targets,
                    receiving_avg_yards = excluded.receiving_avg_yards,
                    receiving_longest = excluded.receiving_longest,
                    receiving_longest_td = excluded.receiving_longest_td,
                    receiving_air_yards = excluded.receiving_air_yards,
                    receiving_yards_after_catch = excluded.receiving_yards_after_catch,
                    receiving_yards_after_contact = excluded.receiving_yards_after_contact,
                    receiving_first_downs = excluded.receiving_first_downs,
                    receiving_broken_tackles = excluded.receiving_broken_tackles,
                    receiving_dropped_passes = excluded.receiving_dropped_passes,
                    receiving_catchable_passes = excluded.receiving_catchable_passes,
                    receiving_redzone_targets = excluded.receiving_redzone_targets
                ''', (
                    game_id,
                    player['id'],
                    team_id,
                    player.get('receptions', 0),
                    player.get('yards', 0),
                    player.get('touchdowns', 0),
                    player.get('targets', 0),
                    player.get('avg_yards', 0),
                    player.get('longest', 0),
                    player.get('longest_touchdown', 0),
                    player.get('air_yards', 0),
                    player.get('yards_after_catch', 0),
                    player.get('yards_after_contact', 0),
                    player.get('first_downs', 0),
                    player.get('broken_tackles', 0),
                    player.get('dropped_passes', 0),
                    player.get('catchable_passes', 0),
                    player.get('redzone_targets', 0)
                ))
                player_count += 1
        
        # Rushing stats
        if 'rushing' in stats and 'players' in stats['rushing']:
            for player in stats['rushing']['players']:
                cursor.execute('''
                INSERT INTO player_stats 
                (game_id, player_id, team_id, 
                 rushes, rushing_yards, rushing_tds, rushing_avg_yards,
                 rushing_longest, rushing_longest_td, rushing_first_downs,
                 rushing_broken_tackles, rushing_yards_after_contact)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(game_id, player_id) DO UPDATE SET
                    rushes = excluded.rushes,
                    rushing_yards = excluded.rushing_yards,
                    rushing_tds = excluded.rushing_tds,
                    rushing_avg_yards = excluded.rushing_avg_yards,
                    rushing_longest = excluded.rushing_longest,
                    rushing_longest_td = excluded.rushing_longest_td,
                    rushing_first_downs = excluded.rushing_first_downs,
                    rushing_broken_tackles = excluded.rushing_broken_tackles,
                    rushing_yards_after_contact = excluded.rushing_yards_after_contact
                ''', (
                    game_id,
                    player['id'],
                    team_id,
                    player.get('attempts', 0),
                    player.get('yards', 0),
                    player.get('touchdowns', 0),
                    player.get('avg_yards', 0),
                    player.get('longest', 0),
                    player.get('longest_touchdown', 0),
                    player.get('first_downs', 0),
                    player.get('broken_tackles', 0),
                    player.get('yards_after_contact', 0)
                ))
                player_count += 1
        
        # Passing stats
        if 'passing' in stats and 'players' in stats['passing']:
            for player in stats['passing']['players']:
                cursor.execute('''
                INSERT INTO player_stats 
                (game_id, player_id, team_id,
                 passing_attempts, passing_completions, passing_yards, passing_tds,
                 passing_interceptions, passing_avg_yards, passing_longest, passing_longest_td,
                 passing_first_downs, passing_sacks, passing_sack_yards)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(game_id, player_id) DO UPDATE SET
                    passing_attempts = excluded.passing_attempts,
                    passing_completions = excluded.passing_completions,
                    passing_yards = excluded.passing_yards,
                    passing_tds = excluded.passing_tds,
                    passing_interceptions = excluded.passing_interceptions,
                    passing_avg_yards = excluded.passing_avg_yards,
                    passing_longest = excluded.passing_longest,
                    passing_longest_td = excluded.passing_longest_td,
                    passing_first_downs = excluded.passing_first_downs,
                    passing_sacks = excluded.passing_sacks,
                    passing_sack_yards = excluded.passing_sack_yards
                ''', (
                    game_id,
                    player['id'],
                    team_id,
                    player.get('attempts', 0),
                    player.get('completions', 0),
                    player.get('yards', 0),
                    player.get('touchdowns', 0),
                    player.get('interceptions', 0),
                    player.get('avg_yards', 0),
                    player.get('longest', 0),
                    player.get('longest_touchdown', 0),
                    player.get('first_downs', 0),
                    player.get('sacks', 0),
                    player.get('sack_yards', 0)
                ))
                player_count += 1

        # Defense stats (team-level)
        if 'defense' in stats:
            defense = stats['defense']
            cursor.execute('''
            INSERT INTO defense_stats
            (game_id, team_id, tackles, assists, combined, sacks, sack_yards,
             interceptions, passes_defended, forced_fumbles, fumble_recoveries,
             qb_hits, tloss, tloss_yards, safeties, def_targets, def_comps,
             blitzes, hurries, knockdowns, missed_tackles, batted_passes,
             three_and_outs_forced, fourth_down_stops, sp_blocks)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(game_id, team_id) DO UPDATE SET
                tackles = excluded.tackles,
                assists = excluded.assists,
                combined = excluded.combined,
                sacks = excluded.sacks,
                sack_yards = excluded.sack_yards,
                interceptions = excluded.interceptions,
                passes_defended = excluded.passes_defended,
                forced_fumbles = excluded.forced_fumbles,
                fumble_recoveries = excluded.fumble_recoveries,
                qb_hits = excluded.qb_hits,
                tloss = excluded.tloss,
                tloss_yards = excluded.tloss_yards,
                safeties = excluded.safeties,
                def_targets = excluded.def_targets,
                def_comps = excluded.def_comps,
                blitzes = excluded.blitzes,
                hurries = excluded.hurries,
                knockdowns = excluded.knockdowns,
                missed_tackles = excluded.missed_tackles,
                batted_passes = excluded.batted_passes,
                three_and_outs_forced = excluded.three_and_outs_forced,
                fourth_down_stops = excluded.fourth_down_stops,
                sp_blocks = excluded.sp_blocks
            ''', (
                game_id,
                team_id,
                defense.get('tackles', 0),
                defense.get('assists', 0),
                defense.get('combined', 0),
                defense.get('sacks', 0),
                defense.get('sack_yards', 0),
                defense.get('interceptions', 0),
                defense.get('passes_defended', 0),
                defense.get('forced_fumbles', 0),
                defense.get('fumble_recoveries', 0),
                defense.get('qb_hits', 0),
                defense.get('tloss', 0),
                defense.get('tloss_yards', 0),
                defense.get('safeties', 0),
                defense.get('def_targets', 0),
                defense.get('def_comps', 0),
                defense.get('blitzes', 0),
                defense.get('hurries', 0),
                defense.get('knockdowns', 0),
                defense.get('missed_tackles', 0),
                defense.get('batted_passes', 0),
                defense.get('three_and_outs_forced', 0),
                defense.get('fourth_down_stops', 0),
                defense.get('sp_blocks', 0)
            ))

    conn.commit()
    conn.close()
    print(f"  [OK] Game {game_id[:8]} - Processed {player_count} player stat entries")
    time.sleep(1)  # Add delay to avoid API rate limits

def sync_play_by_play(game_id):
    """Sync play-by-play data for a specific game
    
    Fetches detailed play-by-play information from SportRadar API and stores it in the database.
    This allows for offline analysis without hitting API rate limits.
    """
    import time
    print(f"Fetching play-by-play data for game {game_id[:8]}...")
    data = api_call(f"https://api.sportradar.com/nfl/official/trial/v7/en/games/{game_id}/pbp.json")
    if not data:
        print(f"  No play-by-play data returned for game {game_id[:8]}")
        return False
    
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    # Check if we already have play-by-play data for this game
    cursor.execute('SELECT COUNT(*) FROM play_by_play WHERE game_id = ?', (game_id,))
    existing_count = cursor.fetchone()[0]
    
    if existing_count > 0:
        print(f"  [SKIP] Game {game_id[:8]} already has {existing_count} plays in database")
        conn.close()
        return True
    
    # Get team IDs for mapping
    summary = data.get('summary', {})
    home = summary.get('home', {})
    away = summary.get('away', {})
    home_id = home.get('id', '')
    away_id = away.get('id', '')
    
    play_count = 0
    periods = data.get('periods', [])
    
    for period in periods:
        period_number = period.get('number', 0)
        period_type = period.get('type', 'quarter')
        
        # Extract drives from pbp list
        drives = period.get('pbp', [])
        
        for drive in drives:
            # Get the offensive team for this drive
            offensive_team_info = drive.get('offensive_team', {})
            offensive_team_id = offensive_team_info.get('id', '')
            
            # Extract plays from events
            events = drive.get('events', [])
            for event in events:
                if event.get('type') == 'play':
                    cursor.execute('''
                    INSERT INTO play_by_play
                    (game_id, period, period_type, sequence, clock, team_id, play_type, description, scoring_play)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ''', (
                        game_id,
                        period_number,
                        period_type,
                        event.get('sequence', 0),
                        event.get('clock', ''),
                        offensive_team_id,
                        event.get('play_type', ''),
                        event.get('description', ''),
                        1 if event.get('scoring_play', False) else 0
                    ))
                    play_count += 1
    
    conn.commit()
    conn.close()
    print(f"  [OK] Game {game_id[:8]} - Stored {play_count} plays")
    time.sleep(1)  # Add delay to avoid API rate limits
    return True

def sync_all_play_by_play():
    """Sync play-by-play data for all closed games without pbp data"""
    print("Syncing play-by-play data for all closed games...")
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    # Find all closed games without play-by-play data
    cursor.execute('''
        SELECT DISTINCT g.game_id, g.week, g.season_year
        FROM games g
        WHERE g.status = 'closed'
        AND NOT EXISTS (
            SELECT 1 FROM play_by_play pbp
            WHERE pbp.game_id = g.game_id
        )
        ORDER BY g.scheduled DESC
    ''')
    
    games = cursor.fetchall()
    conn.close()
    
    print(f"Found {len(games)} closed games without play-by-play data")
    success_count = 0
    fail_count = 0
    
    for (game_id, week, year) in games:
        print(f"  Week {week} ({year}): ", end='')
        if sync_play_by_play(game_id):
            success_count += 1
        else:
            fail_count += 1
    
    print(f"\nCompleted: {success_count} successful, {fail_count} failed")

def sync_depth_charts(year=2025, season_type='REG', week=None):
    """Sync weekly depth chart data

    Args:
        year: Season year (default: 2025)
        season_type: 'PRE' (preseason), 'REG' (regular season), or 'PST' (postseason) (default: 'REG')
        week: Week number (default: current week from games table)
    """
    import time

    # If week not specified, get the current/upcoming week
    if week is None:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        # Find the earliest week with any non-closed games
        cursor.execute('''
            SELECT MIN(week) FROM games
            WHERE season_year = ? AND status != 'closed'
        ''', (year,))
        result = cursor.fetchone()

        # If all games are closed, get the week after the most recent closed game
        if not result or not result[0]:
            cursor.execute('''
                SELECT MAX(week) + 1 FROM games
                WHERE season_year = ? AND status = 'closed'
            ''', (year,))
            result = cursor.fetchone()

        conn.close()

        if result and result[0]:
            week = result[0]
        else:
            week = 1  # Default to week 1 if no games found

    print(f"Syncing depth charts for {year} {season_type} Week {week}...")
    data = api_call(f"https://api.sportradar.com/nfl/official/trial/v7/en/seasons/{year}/{season_type}/{week:02d}/depth_charts.json")
    if not data:
        print(f"  No depth chart data returned for {year} {season_type} Week {week}")
        return

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    depth_count = 0
    for team in data.get('teams', []):
        team_id = team['id']

        # Process offense, defense, and special_teams
        for unit in ['offense', 'defense', 'special_teams']:
            for position_group in team.get(unit, []):
                position_info = position_group.get('position', {})
                position = position_info.get('name', '')

                for player_entry in position_info.get('players', []):
                    player_id = player_entry['id']
                    depth = player_entry.get('depth', 0)

                    cursor.execute('''
                    INSERT INTO depth_charts
                    (player_id, team_id, week, season_year, season_type, position, depth)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(player_id, week, season_year, season_type) DO UPDATE SET
                        team_id = excluded.team_id,
                        position = excluded.position,
                        depth = excluded.depth,
                        updated_at = CURRENT_TIMESTAMP
                    ''', (
                        player_id,
                        team_id,
                        week,
                        year,
                        season_type,
                        position,
                        depth
                    ))
                    depth_count += 1

    conn.commit()
    conn.close()
    print(f"  [OK] Synced {depth_count} depth chart entries for Week {week}")
    time.sleep(1)  # Add delay to avoid API rate limits

def sync_injuries(year=2025, season_type='REG', week=None):
    """Sync weekly injury report

    Args:
        year: Season year (default: 2025)
        season_type: 'PRE' (preseason), 'REG' (regular season), or 'PST' (postseason) (default: 'REG')
        week: Week number (default: current week from games table)
    """
    import time

    # If week not specified, get the UPCOMING week (injury reports are forward-looking)
    if week is None:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        # Find the earliest week with any non-closed games (scheduled, created, time-tbd, flex-schedule, inprogress)
        cursor.execute('''
            SELECT MIN(week) FROM games
            WHERE season_year = ? AND status != 'closed'
        ''', (year,))
        result = cursor.fetchone()

        # If all games are closed, get the week after the most recent closed game
        if not result or not result[0]:
            cursor.execute('''
                SELECT MAX(week) + 1 FROM games
                WHERE season_year = ? AND status = 'closed'
            ''', (year,))
            result = cursor.fetchone()

        conn.close()

        if result and result[0]:
            week = result[0]
        else:
            week = 1  # Default to week 1 if no games found

    print(f"Syncing injuries for {year} {season_type} Week {week}...")
    data = api_call(f"https://api.sportradar.com/nfl/official/trial/v7/en/seasons/{year}/{season_type}/{week}/injuries.json")
    if not data:
        print(f"  No injury data returned for {year} {season_type} Week {week}")
        return

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    injury_count = 0
    for team in data.get('teams', []):
        team_id = team['id']

        for player in team.get('players', []):
            # Get injury details - API returns 'injuries' as an array
            injuries = player.get('injuries', [])

            # Only process players who actually have injuries
            if not injuries:
                continue

            # Take the first injury record (most current)
            injury = injuries[0]
            status = injury.get('status', '')  # Questionable, Doubtful, Out
            injury_type = injury.get('primary', '')  # e.g., Knee, Hamstring
            practice = injury.get('practice', {})
            practice_status = practice.get('status', '') if practice else ''  # e.g., Did Not Participate In Practice
            status_date = injury.get('status_date', '')

            cursor.execute('''
            INSERT INTO injuries
            (player_id, team_id, week, season_year, season_type,
             status, injury_type, practice_status, start_date)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(player_id, week, season_year, season_type) DO UPDATE SET
                team_id = excluded.team_id,
                status = excluded.status,
                injury_type = excluded.injury_type,
                practice_status = excluded.practice_status,
                start_date = excluded.start_date,
                updated_at = CURRENT_TIMESTAMP
            ''', (
                player['id'],
                team_id,
                week,
                year,
                season_type,
                status,
                injury_type,
                practice_status,
                status_date
            ))
            injury_count += 1

    conn.commit()
    conn.close()
    print(f"  [OK] Synced {injury_count} injury records for Week {week}")
    time.sleep(1)  # Add delay to avoid API rate limits

def full_sync():
    """Run full sync of all data"""
    print("Starting full sync...")
    sync_teams()
    sync_players()
    sync_current_week()
    sync_injuries()
    sync_depth_charts()
    print("Sync complete!")

def comprehensive_sync(year=2025, season_type='REG', include_pbp=True):
    """Run comprehensive sync including past games

    Args:
        year: Season year to sync (default: 2025)
        season_type: 'PRE', 'REG', or 'PST' (default: 'REG')
        include_pbp: Whether to sync play-by-play data (default: True)
    """
    print(f"Starting comprehensive sync for {year} {season_type} season...")
    sync_teams()
    sync_players()
    sync_season_schedule(year, season_type)
    sync_all_closed_games()
    sync_injuries(year, season_type)
    sync_depth_charts(year, season_type)
    if include_pbp:
        sync_all_play_by_play()
    print("Comprehensive sync complete!")

def sync_player_stats(player_name: str, year: int = 2025):
    """Sync and display stats for a specific player"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    # 1. Find the player
    print(f"Searching for player '{player_name}'...")
    cursor.execute("SELECT player_id, name, team_id, position FROM players WHERE name LIKE ?", (f"%{player_name}%",))
    matches = cursor.fetchall()
    
    if not matches:
        print(f"No player found matching '{player_name}'. Try running 'full' sync first if the player is missing.")
        conn.close()
        return
    
    if len(matches) > 1:
        print(f"Multiple matches found for '{player_name}':")
        for p in matches:
            print(f"  - {p[1]} ({p[3]}) - Team ID: {p[2]}")
        print("Please be more specific.")
        conn.close()
        return
    
    player_id, full_name, team_id, position = matches[0]
    print(f"Found {full_name} ({position})")
    
    # 2. Find all closed games for this player's team in the target year
    print(f"Finding games for team {team_id} in {year}...")
    cursor.execute('''
        SELECT game_id, week, status, home_team_id, away_team_id 
        FROM games 
        WHERE (home_team_id = ? OR away_team_id = ?) 
        AND season_year = ? 
        AND status = 'closed'
        ORDER BY week
    ''', (team_id, team_id, year))
    
    games = cursor.fetchall()
    
    if not games:
        print(f"No closed games found for team {team_id} in {year}. Maybe run 'season' or 'comprehensive' sync?")
    else:
        print(f"Found {len(games)} closed games. Syncing stats...")
        for game in games:
            game_id = game[0]
            sync_game_stats(game_id)
            
    # 3. Query and display the stats
    print(f"\nSeason Stats for {full_name} ({year}):")
    print("-" * 60)
    
    # We'll just dump all columns from player_stats for this player
    cursor.execute('''
        SELECT 
            g.week,
            ps.passing_yards, ps.passing_tds, ps.passing_interceptions,
            ps.rushing_yards, ps.rushing_tds,
            ps.receptions, ps.receiving_yards, ps.receiving_tds
        FROM player_stats ps
        JOIN games g ON ps.game_id = g.game_id
        WHERE ps.player_id = ? AND g.season_year = ?
        ORDER BY g.week
    ''', (player_id, year))
    
    stats = cursor.fetchall()
    
    if not stats:
        print("No stats recorded for this player yet.")
    else:
        print(f"{'Week':<5} | {'Pass Yds':<10} {'Pass TD':<8} {'Int':<5} | {'Rush Yds':<10} {'Rush TD':<8} | {'Rec':<5} {'Rec Yds':<10} {'Rec TD':<8}")
        print("-" * 80)
        
        totals = {
            'pass_yds': 0, 'pass_td': 0, 'int': 0,
            'rush_yds': 0, 'rush_td': 0,
            'rec': 0, 'rec_yds': 0, 'rec_td': 0
        }
        
        for row in stats:
            week = row[0]
            # Passing
            p_yds, p_td, p_int = row[1] or 0, row[2] or 0, row[3] or 0
            # Rushing
            r_yds, r_td = row[4] or 0, row[5] or 0
            # Receiving
            rec, rec_yds, rec_td = row[6] or 0, row[7] or 0, row[8] or 0
            
            # Update totals
            totals['pass_yds'] += p_yds
            totals['pass_td'] += p_td
            totals['int'] += p_int
            totals['rush_yds'] += r_yds
            totals['rush_td'] += r_td
            totals['rec'] += rec
            totals['rec_yds'] += rec_yds
            totals['rec_td'] += rec_td
            
            print(f"{week:<5} | {p_yds:<10} {p_td:<8} {p_int:<5} | {r_yds:<10} {r_td:<8} | {rec:<5} {rec_yds:<10} {rec_td:<8}")
            
        print("-" * 80)
        print(f"{'TOTAL':<5} | {totals['pass_yds']:<10} {totals['pass_td']:<8} {totals['int']:<5} | {totals['rush_yds']:<10} {totals['rush_td']:<8} | {totals['rec']:<5} {totals['rec_yds']:<10} {totals['rec_td']:<8}")

    conn.close()

if __name__ == "__main__":
    import sys
    
    if len(sys.argv) > 1:
        command = sys.argv[1]
        
        if command == "full":
            # Quick sync - teams, players, current week
            full_sync()
        
        elif command == "comprehensive":
            # Comprehensive sync with season schedule
            year = int(sys.argv[2]) if len(sys.argv) > 2 else 2025
            season_type = sys.argv[3] if len(sys.argv) > 3 else 'REG'
            comprehensive_sync(year, season_type)
        
        elif command == "season":
            # Sync specific season schedule
            year = int(sys.argv[2]) if len(sys.argv) > 2 else 2025
            season_type = sys.argv[3] if len(sys.argv) > 3 else 'REG'
            sync_season_schedule(year, season_type)
        
        elif command == "closed":
            # Sync all closed games without stats
            sync_all_closed_games()
        
        elif command == "update":
            # Update all closed games (refresh stats)
            update_closed_games()
        
        elif command == "week":
            # Usage:
            #   python sync_nfl_data.py week                -> current week
            #   python sync_nfl_data.py week 14             -> week 14 (defaults: 2025 REG)
            #   python sync_nfl_data.py week 14 2025 REG    -> week 14, 2025 REG
            if len(sys.argv) > 2:
                week = int(sys.argv[2])
                year = int(sys.argv[3]) if len(sys.argv) > 3 else 2025
                season_type = sys.argv[4] if len(sys.argv) > 4 else "REG"
                sync_week(week, year=year, season_type=season_type, fetch_all_stats=True)
            else:
                sync_current_week(fetch_all_stats=True)
        
        elif command == "game":
            # Sync specific game
            if len(sys.argv) > 2:
                game_id = sys.argv[2]
                sync_game_stats(game_id)
            else:
                print("Usage: python sync_nfl_data.py game <game_id>")
        
        elif command == "player":
            # Sync stats for a specific player
            if len(sys.argv) > 2:
                player_name = sys.argv[2]
                # Allow for multi-word names if quoted args weren't used or if simple args
                if len(sys.argv) > 3:
                     # e.g. python sync_nfl_data.py player Josh Allen
                    player_name = " ".join(sys.argv[2:])
                sync_player_stats(player_name)
            else:
                print("Usage: python sync_nfl_data.py player <player_name>")
        
        elif command == "injuries":
            # Sync injuries for specific week
            year = int(sys.argv[2]) if len(sys.argv) > 2 else 2025
            season_type = sys.argv[3] if len(sys.argv) > 3 else 'REG'
            week = int(sys.argv[4]) if len(sys.argv) > 4 else None
            sync_injuries(year, season_type, week)

        elif command == "depth":
            # Sync depth charts for specific week
            year = int(sys.argv[2]) if len(sys.argv) > 2 else 2025
            season_type = sys.argv[3] if len(sys.argv) > 3 else 'REG'
            week = int(sys.argv[4]) if len(sys.argv) > 4 else None
            sync_depth_charts(year, season_type, week)

        elif command == "pbp":
            # Sync play-by-play for specific game
            if len(sys.argv) > 2:
                game_id = sys.argv[2]
                sync_play_by_play(game_id)
            else:
                print("Usage: python sync_nfl_data.py pbp <game_id>")

        elif command == "pbp-all":
            # Sync play-by-play for all closed games
            sync_all_play_by_play()

        else:
            print("Usage: python sync_nfl_data.py <command> [args]")
            print("\nCommands:")
            print("  full                          - Quick sync: teams, players, current week with detailed stats, injuries, and depth charts")
            print("  week [week] [year] [type]     - Sync current week OR a specific week (default: week=current, year=2025, type=REG)")
            print("  comprehensive [year] [type]   - Full sync with season schedule and play-by-play (default: 2025 REG)")
            print("  season [year] [type]          - Sync season schedule (default: 2025 REG)")
            print("  closed                        - Sync all closed games without stats")
            print("  update                        - Update/refresh all closed games")
            print("  game <game_id>                - Sync detailed statistics for a specific game")
            print("  player <name>                 - Sync and display season stats for a specific player")
            print("  injuries [year] [type] [week] - Sync injury report (default: 2025 REG current week)")
            print("  depth [year] [type] [week]    - Sync depth charts (default: 2025 REG current week)")
            print("  pbp <game_id>                 - Sync play-by-play data for a specific game")
            print("  pbp-all                       - Sync play-by-play data for all closed games")
            print("\nSeason types: PRE (preseason), REG (regular season), PST (postseason)")
            print("\nNote: All commands automatically fetch detailed game statistics from SportRadar API")
            print("      Play-by-play data is stored in the database to avoid rate limits on subsequent queries")
    else:
        # Default: run full sync
        full_sync()