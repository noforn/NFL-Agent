from agno.tools import tool
import sqlite3
import re

@tool
def query_nfl_stats(sql: str) -> str:
    """Execute SQL query on NFL database with comprehensive 2025 NFL stats.

    Tables:
    - teams: team_id, name, market, alias, conference, division
    - players: player_id, name, team_id, position, jersey
    - games: game_id, scheduled, status, week, season_year, home_team_id, away_team_id, home_score, away_score
    - injuries: player_id, team_id, week, season_year, season_type, status, injury_type, practice_status, start_date, updated_at
    - depth_charts: player_id, team_id, week, season_year, season_type, position, depth, updated_at
    - player_stats: game_id, player_id, team_id, and stats below:
        RECEIVING: receptions, receiving_yards, receiving_tds, receiving_targets, receiving_avg_yards,
                   receiving_longest, receiving_longest_td, receiving_air_yards, receiving_yards_after_catch,
                   receiving_yards_after_contact, receiving_first_downs, receiving_broken_tackles,
                   receiving_dropped_passes, receiving_catchable_passes, receiving_redzone_targets
        RUSHING: rushes, rushing_yards, rushing_tds, rushing_avg_yards, rushing_longest, rushing_longest_td,
                 rushing_first_downs, rushing_broken_tackles, rushing_yards_after_contact
        PASSING: passing_attempts, passing_completions, passing_yards, passing_tds, passing_interceptions,
                 passing_avg_yards, passing_longest, passing_longest_td, passing_first_downs,
                 passing_sacks, passing_sack_yards

    Game Status Values:
    - 'scheduled': Game hasn't started yet
    - 'inprogress': Game is currently being played
    - 'halftime': Game is at halftime
    - 'closed': Game is finished
    
    CURRENT WEEK LOGIC:
    Current week = MIN(week) WHERE status != 'closed'
    This ensures we stay in a week until ALL games (including Monday Night Football) are finished.

    Example: SELECT p.name, ps.receiving_tds, ps.receiving_yards, ps.receiving_targets
             FROM player_stats ps JOIN players p ON ps.player_id = p.player_id
             WHERE p.name LIKE '%Higgins%'

    Injury Example: First get current week: SELECT MIN(week) FROM games WHERE season_year=2025 AND status!='closed'
                    Then: SELECT p.name, i.status, i.injury_type, i.practice_status
                    FROM injuries i JOIN players p ON i.player_id = p.player_id
                    WHERE i.week = <current_week> AND i.season_year = 2025

    Depth Chart Example: First get current week: SELECT MIN(week) FROM games WHERE season_year=2025 AND status!='closed'
                          Then: SELECT p.name, d.position, d.depth
                          FROM depth_charts d JOIN players p ON d.player_id = p.player_id
                          WHERE d.week = <current_week> AND d.season_year = 2025 AND p.name LIKE '%Player%'
    """
    import sqlite3
    
    conn = sqlite3.connect("database/nfl.db")
    cursor = conn.cursor()
    
    try:
        cursor.execute(sql)
        results = cursor.fetchall()
        columns = [desc[0] for desc in cursor.description]
        
        if not results:
            return "No results"
        
        output = " | ".join(columns) + "\n"
        output += "-" * 80 + "\n"
        for row in results:
            output += " | ".join(str(x) for x in row) + "\n"
        
        return output
    except Exception as e:
        return f"Error: {str(e)}"
    finally:
        conn.close()

@tool
def verify_stats(player_name: str, stat_claims: str) -> str:
    """Verify that statistical claims about a player match the database records.

    Args:
        player_name: Name of the player (e.g., "Josh Allen", "Bijan Robinson")
        stat_claims: The statistics you're about to report to the user (e.g., "22/31, 253 yards, 2 TDs in Week 4 vs NE")

    Returns verification result indicating if stats are accurate or showing correct values.

    Use this tool BEFORE responding to the user with player statistics to ensure accuracy.
    The tool will check the database and confirm if your numbers match or provide corrections.

    Example: verify_stats("Josh Allen", "22/31 completions, 253 passing yards, 2 passing TDs, 1 INT vs NE")
    """
    import sqlite3
    import re

    conn = sqlite3.connect("database/nfl.db")
    cursor = conn.cursor()

    try:
        # Find the player
        cursor.execute("""
            SELECT p.player_id, p.name, p.position, t.alias, t.team_id
            FROM players p
            JOIN teams t ON p.team_id = t.team_id
            WHERE p.name LIKE ?
            ORDER BY p.name
            LIMIT 1
        """, (f'%{player_name}%',))

        player = cursor.fetchone()
        if not player:
            return f"Player '{player_name}' not found in database. Cannot verify stats."

        player_id, name, position, team, team_id = player

        # Extract week number from stat_claims if present
        week_match = re.search(r'[Ww]eek\s+(\d+)', stat_claims)
        if week_match:
            week = int(week_match.group(1))

            # Get game for that specific week
            cursor.execute("""
                SELECT g.game_id, g.home_team_id, g.away_team_id, g.week
                FROM games g
                WHERE (g.home_team_id = ? OR g.away_team_id = ?)
                  AND g.week = ?
                  AND g.season_year = 2025
                  AND g.status = 'closed'
                LIMIT 1
            """, (team_id, team_id, week))
        else:
            # Get most recent game
            cursor.execute("""
                SELECT g.game_id, g.home_team_id, g.away_team_id, g.week
                FROM games g
                WHERE (g.home_team_id = ? OR g.away_team_id = ?)
                  AND g.season_year = 2025
                  AND g.status = 'closed'
                ORDER BY g.scheduled DESC
                LIMIT 1
            """, (team_id, team_id))

        game = cursor.fetchone()
        if not game:
            return f"No closed game found for {name}. Cannot verify stats."

        game_id, home_team_id, away_team_id, game_week = game

        # Determine opponent
        opponent_id = away_team_id if team_id == home_team_id else home_team_id
        cursor.execute("SELECT alias FROM teams WHERE team_id = ?", (opponent_id,))
        opponent = cursor.fetchone()
        opponent_alias = opponent[0] if opponent else "Unknown"

        # Get actual stats
        cursor.execute("""
            SELECT receptions, receiving_yards, receiving_tds, receiving_targets,
                   rushes, rushing_yards, rushing_tds,
                   passing_attempts, passing_completions, passing_yards,
                   passing_tds, passing_interceptions
            FROM player_stats
            WHERE player_id = ? AND game_id = ?
        """, (player_id, game_id))

        stats = cursor.fetchone()
        if not stats:
            return f"No stats found for {name} in Week {game_week} vs {opponent_alias}"

        rec, rec_yds, rec_tds, targets, rushes, rush_yds, rush_tds, pass_att, pass_comp, pass_yds, pass_tds, pass_ints = stats

        # Build verification report
        output = f"STAT VERIFICATION for {name} (Week {game_week} vs {opponent_alias}):\n"
        output += "-" * 60 + "\n"

        if position == 'QB':
            output += f"Passing: {pass_comp}/{pass_att} comp, {pass_yds} yds, {pass_tds} TD, {pass_ints} INT\n"
            if rush_yds and rush_yds > 0:
                output += f"Rushing: {rushes} att, {rush_yds} yds, {rush_tds} TD\n"
        elif position in ['RB', 'FB']:
            output += f"Rushing: {rushes} att, {rush_yds} yds, {rush_tds} TD\n"
            output += f"Receiving: {rec} rec, {targets} tgt, {rec_yds} yds, {rec_tds} TD\n"
        elif position in ['WR', 'TE']:
            output += f"Receiving: {rec} rec, {targets} tgt, {rec_yds} yds, {rec_tds} TD\n"

        output += "\nYour claim: " + stat_claims + "\n"
        output += "\nUse the EXACT numbers shown above in your response to the user."

        return output

    except Exception as e:
        return f"Error verifying stats: {str(e)}"
    finally:
        conn.close()
