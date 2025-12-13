from agno.tools import tool
import sqlite3
from typing import Optional

@tool
def verify_defense_stats(defense_team_name: str, opponent_position: str, claimed_stats: str) -> str:
    """Verify defensive matchup statistics against the database.
    
    Args:
        defense_team_name: Name of the defensive team (e.g., "Patriots", "Ravens")
        opponent_position: Position being analyzed (e.g., "RB", "WR", "QB")
        claimed_stats: The statistics you're about to report (e.g., "17.44 pts/game allowed to RBs over 5 games")
    
    Returns verification result with exact database numbers.
    
    Use this AFTER analyze_defense_matchup() and BEFORE presenting stats to the user.
    This ensures all defensive statistics are accurate and match the database.
    
    Example: verify_defense_stats("Patriots", "RB", "17.44 fantasy pts/game allowed over 5 games")
    """
    import sqlite3
    
    conn = sqlite3.connect("database/nfl.db")
    cursor = conn.cursor()
    
    try:
        # Find the defense team
        cursor.execute("""
            SELECT team_id, market, name, alias
            FROM teams
            WHERE alias LIKE ? OR name LIKE ? OR market LIKE ?
        """, (f'%{defense_team_name}%', f'%{defense_team_name}%', f'%{defense_team_name}%'))
        
        defense_team = cursor.fetchone()
        if not defense_team:
            return f"Team '{defense_team_name}' not found in database."
        
        def_team_id, def_market, def_name, def_alias = defense_team
        
        output = f"DEFENSIVE STAT VERIFICATION for {def_market} {def_name} ({def_alias}) vs {opponent_position}:\n"
        output += "-" * 80 + "\n"
        
        # Get all games where this defense played
        cursor.execute("""
            SELECT g.game_id, g.week, g.home_team_id, g.away_team_id
            FROM games g
            WHERE (g.home_team_id = ? OR g.away_team_id = ?)
              AND g.season_year = 2025
              AND g.status = 'closed'
            ORDER BY g.scheduled DESC
        """, (def_team_id, def_team_id))
        
        defense_games = cursor.fetchall()
        total_fantasy_points = 0
        games_with_position = 0
        
        for game_id, week, home_team_id, away_team_id in defense_games:
            opponent_team_id = away_team_id if home_team_id == def_team_id else home_team_id
            
            cursor.execute("""
                SELECT
                    SUM(COALESCE(ps.receiving_tds, 0) * 6 +
                        COALESCE(ps.receiving_yards, 0) / 10.0 +
                        COALESCE(ps.receptions, 0) * 1 +
                        COALESCE(ps.rushing_tds, 0) * 6 +
                        COALESCE(ps.rushing_yards, 0) / 10.0 +
                        COALESCE(ps.passing_tds, 0) * 4 +
                        COALESCE(ps.passing_yards, 0) / 25.0 -
                        COALESCE(ps.passing_interceptions, 0) * 1) as total_fantasy_points
                FROM player_stats ps
                JOIN players p ON ps.player_id = p.player_id
                WHERE ps.game_id = ?
                  AND ps.team_id = ?
                  AND p.position = ?
            """, (game_id, opponent_team_id, opponent_position))
            
            result = cursor.fetchone()
            if result and result[0]:
                fantasy_pts = result[0]
                total_fantasy_points += fantasy_pts
                games_with_position += 1
        
        if games_with_position > 0:
            avg_fantasy_points = total_fantasy_points / games_with_position
            output += f"VERIFIED STATS:\n"
            output += f"Games analyzed: {games_with_position}\n"
            output += f"Average fantasy points allowed to {opponent_position}: {avg_fantasy_points:.2f} pts/game\n"
            output += f"Total fantasy points allowed: {total_fantasy_points:.2f}\n\n"
            
            output += f"Your claim: {claimed_stats}\n\n"
            
            # Compare with league average
            cursor.execute("""
                SELECT AVG(fantasy_pts) as league_avg
                FROM (
                    SELECT
                        ds.team_id,
                        g.game_id,
                        SUM(COALESCE(ps.receiving_tds, 0) * 6 +
                            COALESCE(ps.receiving_yards, 0) / 10.0 +
                            COALESCE(ps.receptions, 0) * 1 +
                            COALESCE(ps.rushing_tds, 0) * 6 +
                            COALESCE(ps.rushing_yards, 0) / 10.0 +
                            COALESCE(ps.passing_tds, 0) * 4 +
                            COALESCE(ps.passing_yards, 0) / 25.0 -
                            COALESCE(ps.passing_interceptions, 0) * 1) as fantasy_pts
                    FROM defense_stats ds
                    JOIN games g ON ds.game_id = g.game_id
                    JOIN player_stats ps ON ps.game_id = g.game_id
                    JOIN players p ON ps.player_id = p.player_id
                    WHERE g.season_year = 2025
                      AND g.status = 'closed'
                      AND p.position = ?
                      AND ps.team_id != ds.team_id
                    GROUP BY ds.team_id, g.game_id
                )
            """, (opponent_position,))
            
            league_result = cursor.fetchone()
            if league_result and league_result[0]:
                league_avg = league_result[0]
                output += f"League average vs {opponent_position}: {league_avg:.2f} pts/game\n"
                
                diff_pct = ((avg_fantasy_points / league_avg) - 1) * 100
                if avg_fantasy_points < league_avg:
                    output += f"Defense allows {abs(diff_pct):.1f}% BELOW league average (TOUGH matchup)\n"
                else:
                    output += f"Defense allows {abs(diff_pct):.1f}% ABOVE league average (FAVORABLE matchup)\n"
            
            output += "\nUSE THESE EXACT NUMBERS in your response to the user.\n"
        else:
            output += f"No games found with {opponent_position} stats for {def_alias}.\n"
        
        return output
        
    except Exception as e:
        return f"Error verifying defense stats: {str(e)}"
    finally:
        conn.close()

@tool
def analyze_defense_matchup(defense_team_name: str, opponent_player_name: Optional[str] = None, opponent_position: Optional[str] = None) -> str:
    """Analyze defensive matchup for a specific team and opponent player/position.

    Args:
        defense_team_name: Defensive team to analyze (e.g., "Ravens", "49ers", "BAL", "SF")
        opponent_player_name: Specific player facing this defense (e.g., "Josh Allen") (optional)
        opponent_position: Position to analyze (QB, RB, WR, TE) if no player specified (optional)

    Returns comprehensive defensive matchup analysis including:
    - Defense stats across all games (sacks, INT, pressure rate, etc.)
    - Fantasy points allowed to the position (average per game)
    - Defensive ranking vs position (top 10, average, bottom 10)
    - Recent trend (last 3 games vs season average)
    - Key insights for start/sit decisions

    Use this for matchup analysis like:
    - "How does Josh Allen perform against the Ravens defense?"
    - "Is the Steelers defense good against RBs?"
    - "Should I start my WR against the 49ers?"

    Example: analyze_defense_matchup("Ravens", opponent_player_name="Josh Allen")
    Example: analyze_defense_matchup("49ers", opponent_position="RB")
    """
    import sqlite3

    conn = sqlite3.connect("database/nfl.db")
    cursor = conn.cursor()

    try:
        # Find the defense team
        cursor.execute("""
            SELECT team_id, market, name, alias
            FROM teams
            WHERE alias LIKE ? OR name LIKE ? OR market LIKE ?
        """, (f'%{defense_team_name}%', f'%{defense_team_name}%', f'%{defense_team_name}%'))

        defense_team = cursor.fetchone()
        if not defense_team:
            return f"Team '{defense_team_name}' not found in database."

        def_team_id, def_market, def_name, def_alias = defense_team
        full_team_name = f"{def_market} {def_name} ({def_alias})"

        output = "=" * 80 + "\n"
        output += f"DEFENSIVE MATCHUP ANALYSIS: {full_team_name}\n"
        output += "=" * 80 + "\n\n"

        # If player specified, find their position
        if opponent_player_name:
            cursor.execute("""
                SELECT player_id, name, position, team_id
                FROM players
                WHERE name LIKE ?
            """, (f'%{opponent_player_name}%',))

            player = cursor.fetchone()
            if not player:
                return f"Player '{opponent_player_name}' not found."

            player_id, player_name, position, player_team_id = player
            opponent_position = position

            # Get player's team
            cursor.execute("SELECT market, name, alias FROM teams WHERE team_id = ?", (player_team_id,))
            player_team = cursor.fetchone()
            player_team_name = f"{player_team[0]} {player_team[1]}" if player_team else "Unknown"

            output += f"OPPONENT: {player_name} ({position}) - {player_team_name}\n\n"
        elif opponent_position:
            output += f"ANALYZING DEFENSE VS {opponent_position}\n\n"
        else:
            return "Error: Must specify either opponent_player_name or opponent_position"

        # Get defense season stats
        cursor.execute("""
            SELECT
                COUNT(DISTINCT ds.game_id) as games,
                AVG(ds.sacks) as avg_sacks,
                AVG(ds.qb_hits) as avg_qb_hits,
                AVG(ds.interceptions) as avg_ints,
                AVG(ds.passes_defended) as avg_passes_defended,
                AVG(ds.forced_fumbles) as avg_forced_fumbles,
                AVG(ds.tloss) as avg_tloss,
                SUM(ds.sacks) as total_sacks,
                SUM(ds.interceptions) as total_ints,
                AVG(ds.three_and_outs_forced) as avg_three_and_outs,
                AVG(ds.fourth_down_stops) as avg_fourth_down_stops
            FROM defense_stats ds
            JOIN games g ON ds.game_id = g.game_id
            WHERE ds.team_id = ? AND g.season_year = 2025 AND g.status = 'closed'
        """, (def_team_id,))

        defense_stats = cursor.fetchone()
        games_played = defense_stats[0] or 0

        if games_played == 0:
            return f"No defensive stats found for {full_team_name} in 2025"

        output += f"DEFENSE SEASON STATS ({games_played} games):\n"
        output += "-" * 80 + "\n"
        output += f"Sacks/Game: {defense_stats[1]:.1f} ({defense_stats[7]} total)\n"
        output += f"QB Hits/Game: {defense_stats[2]:.1f}\n"
        output += f"Interceptions/Game: {defense_stats[3]:.1f} ({defense_stats[8]} total)\n"
        output += f"Passes Defended/Game: {defense_stats[4]:.1f}\n"
        output += f"Forced Fumbles/Game: {defense_stats[5]:.1f}\n"
        output += f"Tackles for Loss/Game: {defense_stats[6]:.1f}\n"
        output += f"3-and-Outs Forced/Game: {defense_stats[9]:.1f}\n"
        output += f"4th Down Stops/Game: {defense_stats[10]:.1f}\n\n"

        # Calculate fantasy points allowed to position
        output += f"FANTASY POINTS ALLOWED TO {opponent_position}:\n"
        output += "-" * 80 + "\n"

        # Get all games where this defense played
        cursor.execute("""
            SELECT g.game_id, g.home_team_id, g.away_team_id
            FROM games g
            WHERE (g.home_team_id = ? OR g.away_team_id = ?)
              AND g.season_year = 2025
              AND g.status = 'closed'
            ORDER BY g.scheduled DESC
        """, (def_team_id, def_team_id))

        defense_games = cursor.fetchall()

        # Calculate fantasy points allowed per game to this position
        total_fantasy_points = 0
        games_with_position = 0
        recent_games_points = []  # Last 3 games

        for game_id, home_team_id, away_team_id in defense_games:
            # Opponent is the other team
            opponent_team_id = away_team_id if home_team_id == def_team_id else home_team_id

            # Get all players of this position from opponent team in this game
            cursor.execute("""
                SELECT
                    SUM(COALESCE(ps.receiving_tds, 0) * 6 +
                        COALESCE(ps.receiving_yards, 0) / 10.0 +
                        COALESCE(ps.receptions, 0) * 1 +
                        COALESCE(ps.rushing_tds, 0) * 6 +
                        COALESCE(ps.rushing_yards, 0) / 10.0 +
                        COALESCE(ps.passing_tds, 0) * 4 +
                        COALESCE(ps.passing_yards, 0) / 25.0 -
                        COALESCE(ps.passing_interceptions, 0) * 1) as total_fantasy_points
                FROM player_stats ps
                JOIN players p ON ps.player_id = p.player_id
                WHERE ps.game_id = ?
                  AND ps.team_id = ?
                  AND p.position = ?
            """, (game_id, opponent_team_id, opponent_position))

            result = cursor.fetchone()
            if result and result[0]:
                fantasy_pts = result[0]
                total_fantasy_points += fantasy_pts
                games_with_position += 1

                if len(recent_games_points) < 3:
                    recent_games_points.append(fantasy_pts)

        if games_with_position > 0:
            avg_fantasy_points = total_fantasy_points / games_with_position
            output += f"Average Fantasy Points Allowed: {avg_fantasy_points:.2f} pts/game\n"
            output += f"Total Games vs {opponent_position}: {games_with_position}\n"

            # Recent trend
            if len(recent_games_points) >= 3:
                recent_avg = sum(recent_games_points) / len(recent_games_points)
                output += f"Last 3 Games Average: {recent_avg:.2f} pts/game\n"

                if recent_avg > avg_fantasy_points * 1.15:
                    output += f"[UP] TRENDING WORSE - Allowing {((recent_avg / avg_fantasy_points - 1) * 100):.1f}% more points lately\n"
                elif recent_avg < avg_fantasy_points * 0.85:
                    output += f"[DOWN] TRENDING BETTER - Allowing {((1 - recent_avg / avg_fantasy_points) * 100):.1f}% fewer points lately\n"
                else:
                    output += "[STABLE] CONSISTENT - Recent performance matches season average\n"

            output += "\n"

            # Defensive ranking context
            output += "RANKING CONTEXT:\n"
            output += "-" * 80 + "\n"

            # Compare to league average for this position
            cursor.execute("""
                SELECT AVG(fantasy_pts) as league_avg
                FROM (
                    SELECT
                        ds.team_id,
                        g.game_id,
                        SUM(COALESCE(ps.receiving_tds, 0) * 6 +
                            COALESCE(ps.receiving_yards, 0) / 10.0 +
                            COALESCE(ps.receptions, 0) * 1 +
                            COALESCE(ps.rushing_tds, 0) * 6 +
                            COALESCE(ps.rushing_yards, 0) / 10.0 +
                            COALESCE(ps.passing_tds, 0) * 4 +
                            COALESCE(ps.passing_yards, 0) / 25.0 -
                            COALESCE(ps.passing_interceptions, 0) * 1) as fantasy_pts
                    FROM defense_stats ds
                    JOIN games g ON ds.game_id = g.game_id
                    JOIN player_stats ps ON ps.game_id = g.game_id
                    JOIN players p ON ps.player_id = p.player_id
                    WHERE g.season_year = 2025
                      AND g.status = 'closed'
                      AND p.position = ?
                      AND ps.team_id != ds.team_id
                    GROUP BY ds.team_id, g.game_id
                )
            """, (opponent_position,))

            league_result = cursor.fetchone()
            if league_result and league_result[0]:
                league_avg = league_result[0]
                output += f"League Average vs {opponent_position}: {league_avg:.2f} pts/game\n"

                if avg_fantasy_points < league_avg * 0.90:
                    output += f"[TOUGH] TOUGH MATCHUP - Defense ranks in TOP 10, allowing {((1 - avg_fantasy_points / league_avg) * 100):.1f}% below average\n"
                elif avg_fantasy_points > league_avg * 1.10:
                    output += f"[FAVORABLE] FAVORABLE MATCHUP - Defense ranks in BOTTOM 10, allowing {((avg_fantasy_points / league_avg - 1) * 100):.1f}% above average\n"
                else:
                    output += f"[AVERAGE] AVERAGE MATCHUP - Defense allows league-average points to {opponent_position}\n"
        else:
            output += f"No games found against {opponent_position} this season.\n"

        output += "\n" + "=" * 80 + "\n"

        # Position-specific insights
        output += "KEY INSIGHTS:\n"
        output += "-" * 80 + "\n"

        if opponent_position == 'QB':
            pressure_rate = (defense_stats[1] + defense_stats[2]) / games_played  # sacks + qb_hits
            if pressure_rate >= 4.0:
                output += f"- HIGH PRESSURE DEFENSE: {pressure_rate:.1f} total pressures/game (sacks + hits)\n"
                output += "- QBs may struggle with time to throw - expect rushed passes\n"
            if defense_stats[3] >= 0.8:
                output += f"- BALL HAWK SECONDARY: {defense_stats[3]:.1f} INT/game - risky matchup for turnovers\n"

        elif opponent_position in ['RB', 'FB']:
            if defense_stats[6] >= 2.0:
                output += f"- STRONG RUN DEFENSE: {defense_stats[6]:.1f} tackles for loss/game\n"
                output += "- RBs may struggle to find running lanes - check pass-catching ability\n"

        elif opponent_position in ['WR', 'TE']:
            if defense_stats[4] >= 10.0:
                output += f"- TIGHT COVERAGE: {defense_stats[4]:.1f} passes defended/game\n"
                output += "- Expect contested catches and limited separation\n"

        output += "\n"
        output += "RECOMMENDATION:\n"
        if games_with_position > 0 and league_result and league_result[0]:
            if avg_fantasy_points < league_avg * 0.90:
                output += f"[AVOID] AVOID - This is a TOUGH matchup. Consider benching {opponent_position if not opponent_player_name else player_name}.\n"
            elif avg_fantasy_points > league_avg * 1.10:
                output += f"[START] START - This is a FAVORABLE matchup. {opponent_position if not opponent_player_name else player_name} should have a good game.\n"
            else:
                output += f"[NEUTRAL] NEUTRAL - Average matchup. Start your studs, consider other factors for borderline players.\n"

        output += "=" * 80 + "\n"

        return output

    except Exception as e:
        return f"Error analyzing defense matchup: {str(e)}"
    finally:
        conn.close()
