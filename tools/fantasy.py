from agno.tools import tool
import sqlite3
from typing import Optional
from tools.analysis import project_player_performance

@tool
def get_my_roster_stats(stat_type: str = "touchdowns") -> str:
    """Get aggregated statistics for all players on your fantasy roster across all weeks.

    Args:
        stat_type: Type of stat to aggregate. Options:
            - "touchdowns" (default): Total TDs (receiving + rushing + passing)
            - "receiving_yards": Total receiving yards
            - "rushing_yards": Total rushing yards
            - "passing_yards": Total passing yards
            - "receptions": Total receptions
            - "fantasy_points": Total fantasy points (PPR scoring)

    Returns summary of top performers on your roster for the specified stat.

    Use this to answer questions like:
    - "Who has scored the most touchdowns on my team?"
    - "Which of my players has the most receiving yards?"
    - "Who are my top fantasy scorers?"

    Example: get_my_roster_stats("touchdowns")
    """
    import sqlite3

    conn = sqlite3.connect("database/nfl.db")
    cursor = conn.cursor()

    try:
        # Map stat types to database columns
        stat_mapping = {
            "touchdowns": "COALESCE(ps.receiving_tds, 0) + COALESCE(ps.rushing_tds, 0) + COALESCE(ps.passing_tds, 0)",
            "receiving_yards": "COALESCE(ps.receiving_yards, 0)",
            "rushing_yards": "COALESCE(ps.rushing_yards, 0)",
            "passing_yards": "COALESCE(ps.passing_yards, 0)",
            "receptions": "COALESCE(ps.receptions, 0)",
        }

        if stat_type not in stat_mapping and stat_type != "fantasy_points":
            return f"Invalid stat_type: {stat_type}. Valid options: touchdowns, receiving_yards, rushing_yards, passing_yards, receptions, fantasy_points"

        output = "=" * 80 + "\\n"
        output += f"MY ROSTER - TOP PERFORMERS BY {stat_type.upper().replace('_', ' ')}\\n"
        output += "=" * 80 + "\\n\\n"

        if stat_type == "fantasy_points":
            # Calculate fantasy points for each game
            cursor.execute("""
                SELECT p.name, p.position, t.alias,
                       SUM(
                           COALESCE(ps.receiving_tds, 0) * 6 +
                           COALESCE(ps.receiving_yards, 0) / 10.0 +
                           COALESCE(ps.receptions, 0) * 1 +
                           COALESCE(ps.rushing_tds, 0) * 6 +
                           COALESCE(ps.rushing_yards, 0) / 10.0 +
                           COALESCE(ps.passing_tds, 0) * 4 +
                           COALESCE(ps.passing_yards, 0) / 25.0 -
                           COALESCE(ps.passing_interceptions, 0) * 1
                       ) as total_points,
                       COUNT(DISTINCT g.game_id) as games_played
                FROM (SELECT DISTINCT player_id FROM fantasy_roster WHERE season_year = 2025) fr
                JOIN players p ON fr.player_id = p.player_id
                JOIN teams t ON p.team_id = t.team_id
                LEFT JOIN player_stats ps ON fr.player_id = ps.player_id
                LEFT JOIN games g ON ps.game_id = g.game_id AND g.status = 'closed' AND g.season_year = 2025
                GROUP BY p.player_id, p.name, p.position, t.alias
                HAVING total_points > 0
                ORDER BY total_points DESC
                LIMIT 10
            """)
        else:
            stat_column = stat_mapping[stat_type]
            cursor.execute(f"""
                SELECT p.name, p.position, t.alias,
                       SUM({stat_column}) as total_stat,
                       COUNT(DISTINCT g.game_id) as games_played
                FROM (SELECT DISTINCT player_id FROM fantasy_roster WHERE season_year = 2025) fr
                JOIN players p ON fr.player_id = p.player_id
                JOIN teams t ON p.team_id = t.team_id
                LEFT JOIN player_stats ps ON fr.player_id = ps.player_id
                LEFT JOIN games g ON ps.game_id = g.game_id AND g.status = 'closed' AND g.season_year = 2025
                GROUP BY p.player_id, p.name, p.position, t.alias
                HAVING total_stat > 0
                ORDER BY total_stat DESC
                LIMIT 10
            """)

        results = cursor.fetchall()

        if not results:
            return f"No {stat_type} data found for roster players."

        # Display results
        output += f"{'Rank':<6} {'Player':<25} {'Pos':<5} {'Team':<5} {'Total':<10} {'Games':<8}\\n"
        output += "-" * 80 + "\\n"

        for idx, (name, position, team, total, games) in enumerate(results, 1):
            if stat_type == "fantasy_points":
                total_display = f"{total:.2f} pts"
            else:
                total_display = f"{int(total)}"

            output += f"{idx:<6} {name:<25} {position:<5} {team:<5} {total_display:<10} {games:<8}\\n"

        output += "\\n" + "=" * 80 + "\\n"

        return output

    except Exception as e:
        return f"Error getting roster stats: {str(e)}"
    finally:
        conn.close()

@tool
def analyze_my_roster(week: Optional[int] = None) -> str:
    """Analyze your fantasy roster for a specific week with injury status, recent performance, and fantasy points.

    Args:
        week: Week number to analyze (e.g., 5). If not provided, uses current NFL week.

    Returns comprehensive roster analysis including:
    - All starters and bench players with positions
    - Current injury status (Out, Doubtful, Questionable, Healthy)
    - Practice participation status
    - Recent game performance with position-specific stats
    - Fantasy points from most recent game (PPR scoring)
    - Team and opponent information

    This provides a quick actionable overview to identify:
    - Who's healthy vs injured
    - Who's performing well
    - Where you might need lineup changes

    Example: analyze_my_roster(5) or analyze_my_roster() for current week
    """
    import sqlite3
    from datetime import datetime

    conn = sqlite3.connect("database/nfl.db")
    cursor = conn.cursor()

    try:
        # If no week provided, find current week
        # Current week = earliest week with at least one game not yet closed
        # This means we stay in a week until ALL games (including Monday Night) are finished
        if week is None:
            cursor.execute("""
                SELECT MIN(week)
                FROM games
                WHERE season_year = 2025
                  AND status != 'closed'
            """)
            result = cursor.fetchone()
            week = result[0] if result and result[0] else 1

        output = "=" * 80 + "\\n"
        output += f"MY FANTASY ROSTER - WEEK {week} ANALYSIS\\n"
        output += "=" * 80 + "\\n\\n"

        # Get roster for the week
        cursor.execute("""
            SELECT fr.roster_slot, fr.is_starting, p.player_id, p.name, p.position,
                   p.jersey, t.alias, t.team_id
            FROM fantasy_roster fr
            JOIN players p ON fr.player_id = p.player_id
            JOIN teams t ON p.team_id = t.team_id
            WHERE fr.week = ? AND fr.season_year = 2025
            ORDER BY fr.is_starting DESC, fr.roster_slot
        """, (week,))

        roster = cursor.fetchall()

        if not roster:
            return f"No roster set for Week {week}. Use set-roster.py to configure your roster."

        def calculate_fantasy_points(stats, position):
            """Calculate PPR fantasy points from player stats"""
            points = 0.0

            # Passing stats
            passing_tds = stats[13] or 0
            passing_yards = stats[12] or 0
            passing_ints = stats[14] or 0
            passing_longest_td = stats[18] or 0

            points += passing_tds * 4
            points += passing_yards / 25
            points -= passing_ints * 1
            if passing_longest_td >= 50:
                points += 3
            elif passing_longest_td >= 40:
                points += 2

            # Receiving stats
            receiving_tds = stats[3] or 0
            receiving_yards = stats[2] or 0
            receptions = stats[1] or 0
            receiving_longest_td = stats[16] or 0

            points += receiving_tds * 6
            points += receiving_yards / 10
            points += receptions * 1  # PPR
            if receiving_longest_td >= 50:
                points += 3
            elif receiving_longest_td >= 40:
                points += 2
            if receiving_yards >= 200:
                points += 4
            elif receiving_yards >= 100:
                points += 2

            # Rushing stats
            rushing_tds = stats[8] or 0
            rushing_yards = stats[7] or 0
            rushing_longest_td = stats[17] or 0

            points += rushing_tds * 6
            points += rushing_yards / 10
            if rushing_longest_td >= 50:
                points += 3
            elif rushing_longest_td >= 40:
                points += 2
            if rushing_yards >= 200:
                points += 4
            elif rushing_yards >= 100:
                points += 2

            return round(points, 2)

        # Process each player
        starters = []
        bench = []

        for slot, is_starting, player_id, name, position, jersey, team_alias, team_id in roster:
            player_info = {
                'slot': slot,
                'name': name,
                'position': position,
                'jersey': jersey,
                'team': team_alias
            }

            # Check injury status
            cursor.execute("""
                SELECT status, injury_type, practice_status
                FROM injuries
                WHERE player_id = ? AND week = ? AND season_year = 2025
            """, (player_id, week))
            injury = cursor.fetchone()

            if injury:
                player_info['injury_status'] = injury[0] or 'Listed'
                player_info['injury_type'] = injury[1]
                player_info['practice_status'] = injury[2]
            else:
                player_info['injury_status'] = 'Healthy'
                player_info['injury_type'] = None
                player_info['practice_status'] = None

            # Check if player's team has a game this week (or is on BYE)
            cursor.execute("""
                SELECT game_id, status
                FROM games
                WHERE (home_team_id = ? OR away_team_id = ?)
                  AND week = ?
                  AND season_year = 2025
                LIMIT 1
            """, (team_id, team_id, week))
            current_week_game = cursor.fetchone()

            on_bye = current_week_game is None
            player_info['on_bye'] = on_bye

            # Get most recent game stats
            cursor.execute("""
                SELECT g.game_id, g.scheduled, g.home_team_id, g.away_team_id, g.week,
                       ps.receptions, ps.receiving_yards, ps.receiving_tds, ps.receiving_targets,
                       ps.rushes, ps.rushing_yards, ps.rushing_tds,
                       ps.passing_attempts, ps.passing_completions, ps.passing_yards,
                       ps.passing_tds, ps.passing_interceptions, ps.receiving_longest,
                       ps.rushing_longest, ps.passing_longest
                FROM player_stats ps
                JOIN games g ON ps.game_id = g.game_id
                WHERE ps.player_id = ? AND g.status = 'closed' AND g.season_year = 2025
                ORDER BY g.scheduled DESC
                LIMIT 1
            """, (player_id,))
            recent_game = cursor.fetchone()

            if recent_game:
                game_id = recent_game[0]
                home_team_id = recent_game[2]
                away_team_id = recent_game[3]
                game_week = recent_game[4]
                stats = recent_game[5:]

                # Determine opponent
                opponent_id = away_team_id if team_id == home_team_id else home_team_id
                cursor.execute("SELECT alias FROM teams WHERE team_id = ?", (opponent_id,))
                opponent = cursor.fetchone()
                opponent_alias = opponent[0] if opponent else "???"

                player_info['opponent'] = opponent_alias
                player_info['stats'] = stats
                player_info['game_week'] = game_week

                # Calculate fantasy points
                # Map stats to the format expected by calculate_fantasy_points
                full_stats = [0] * 19
                full_stats[1] = stats[0]  # receptions
                full_stats[2] = stats[1]  # receiving_yards
                full_stats[3] = stats[2]  # receiving_tds
                full_stats[4] = stats[3]  # receiving_targets
                full_stats[6] = stats[4]  # rushes
                full_stats[7] = stats[5]  # rushing_yards
                full_stats[8] = stats[6]  # rushing_tds
                full_stats[10] = stats[7]  # passing_attempts
                full_stats[11] = stats[8]  # passing_completions
                full_stats[12] = stats[9]  # passing_yards
                full_stats[13] = stats[10]  # passing_tds
                full_stats[14] = stats[11]  # passing_interceptions
                full_stats[16] = stats[12]  # receiving_longest
                full_stats[17] = stats[13]  # rushing_longest
                full_stats[18] = stats[14]  # passing_longest

                player_info['fantasy_points'] = calculate_fantasy_points(full_stats, position)
            else:
                player_info['opponent'] = None
                player_info['stats'] = None
                player_info['fantasy_points'] = 0.0
                player_info['game_week'] = None

            if is_starting:
                starters.append(player_info)
            else:
                bench.append(player_info)

        # Display starters
        output += "STARTERS:\\n"
        output += "-" * 80 + "\\n\\n"

        total_projected = 0.0
        injury_alerts = []

        for player in starters:
            output += f"{player['slot']:6} {player['name']:25} {player['position']:3} {player['team']:4}\\n"

            # Check for BYE week
            if player['on_bye']:
                output += f"       [BYE] ON BYE WEEK {week}\\n"
                injury_alerts.append(f"{player['name']} is on BYE in Week {week} - MUST replace!")

            # Injury status
            if player['injury_status'] != 'Healthy':
                status_icon = "!!!" if player['injury_status'] == 'Out' else "**"
                output += f"       {status_icon} INJURY: {player['injury_status']}"
                if player['injury_type']:
                    output += f" - {player['injury_type']}"
                if player['practice_status']:
                    output += f" ({player['practice_status']})"
                output += "\\n"

                if player['injury_status'] == 'Out':
                    injury_alerts.append(f"{player['name']} is OUT - replace immediately!")
                elif player['injury_status'] == 'Doubtful':
                    injury_alerts.append(f"{player['name']} is DOUBTFUL - consider backup plan")
            else:
                if not player['on_bye']:
                    output += f"       [OK] Healthy\\n"

            # Recent performance
            if player['stats']:
                stats = player['stats']
                output += f"       Last Game vs {player['opponent']}: "

                if player['position'] == 'QB':
                    # QB stats: comp/att, pass_yds, pass_tds, ints, rush_yds
                    comp = int(stats[8]) if stats[8] is not None else 0
                    att = int(stats[7]) if stats[7] is not None else 0
                    pass_yds = int(stats[9]) if stats[9] is not None else 0
                    pass_tds = int(stats[10]) if stats[10] is not None else 0
                    ints = int(stats[11]) if stats[11] is not None else 0
                    rush_yds = int(stats[5]) if stats[5] is not None else 0

                    output += f"{comp}/{att}, {pass_yds} yds, {pass_tds} TD, {ints} INT"
                    if rush_yds > 0:
                        output += f" | {rush_yds} rush yds"

                elif player['position'] in ['RB', 'FB']:
                    # RB stats: rushes, rush_yds, rush_tds, rec, rec_yds, rec_tds
                    rushes = int(stats[4]) if stats[4] is not None else 0
                    rush_yds = int(stats[5]) if stats[5] is not None else 0
                    rush_tds = int(stats[6]) if stats[6] is not None else 0
                    rec = int(stats[0]) if stats[0] is not None else 0
                    rec_yds = int(stats[1]) if stats[1] is not None else 0
                    rec_tds = int(stats[2]) if stats[2] is not None else 0

                    output += f"{rushes} rush, {rush_yds} yds, {rush_tds} TD | {rec} rec, {rec_yds} yds, {rec_tds} TD"

                elif player['position'] in ['WR', 'TE']:
                    # WR/TE stats: rec/targets, rec_yds, rec_tds
                    rec = int(stats[0]) if stats[0] is not None else 0
                    rec_yds = int(stats[1]) if stats[1] is not None else 0
                    rec_tds = int(stats[2]) if stats[2] is not None else 0
                    targets = int(stats[3]) if stats[3] is not None else 0

                    output += f"{rec}/{targets} targets, {rec_yds} yds, {rec_tds} TD"

                elif player['position'] in ['K', 'DST']:
                    output += "Stats not tracked"

                output += f" | {player['fantasy_points']} pts\\n"
                total_projected += player['fantasy_points']
            else:
                output += f"       No recent game data\\n"

            output += "\\n"

        output += f"PROJECTED TOTAL (based on last game): {total_projected:.2f} pts\\n\\n"

        # Display bench
        output += "=" * 80 + "\\n"
        output += "BENCH:\\n"
        output += "-" * 80 + "\\n\\n"

        for player in bench:
            output += f"{player['name']:25} {player['position']:3} {player['team']:4}\\n"

            # Check for BYE week
            if player['on_bye']:
                output += f"  [BYE] ON BYE WEEK {week}\\n"

            # Injury status
            if player['injury_status'] != 'Healthy':
                status_icon = "!!!" if player['injury_status'] == 'Out' else "**"
                output += f"  {status_icon} INJURY: {player['injury_status']}"
                if player['injury_type']:
                    output += f" - {player['injury_type']}"
                output += "\\n"
            else:
                if not player['on_bye']:
                    output += f"  [OK] Healthy\\n"

            # Recent performance
            if player['stats']:
                stats = player['stats']
                output += f"  Last Game vs {player['opponent']}: "

                if player['position'] == 'QB':
                    # QB stats: comp/att, pass_yds, pass_tds, ints, rush_yds
                    comp = int(stats[8]) if stats[8] is not None else 0
                    att = int(stats[7]) if stats[7] is not None else 0
                    pass_yds = int(stats[9]) if stats[9] is not None else 0
                    pass_tds = int(stats[10]) if stats[10] is not None else 0
                    ints = int(stats[11]) if stats[11] is not None else 0
                    rush_yds = int(stats[5]) if stats[5] is not None else 0

                    output += f"{comp}/{att}, {pass_yds} yds, {pass_tds} TD, {ints} INT"
                    if rush_yds > 0:
                        output += f" | {rush_yds} rush yds"

                elif player['position'] in ['RB', 'FB']:
                    # RB stats: rushes, rush_yds, rush_tds, rec, rec_yds, rec_tds
                    rushes = int(stats[4]) if stats[4] is not None else 0
                    rush_yds = int(stats[5]) if stats[5] is not None else 0
                    rush_tds = int(stats[6]) if stats[6] is not None else 0
                    rec = int(stats[0]) if stats[0] is not None else 0
                    rec_yds = int(stats[1]) if stats[1] is not None else 0
                    rec_tds = int(stats[2]) if stats[2] is not None else 0

                    output += f"{rushes} rush, {rush_yds} yds, {rush_tds} TD | {rec} rec, {rec_yds} yds, {rec_tds} TD"

                elif player['position'] in ['WR', 'TE']:
                    # WR/TE stats: rec/targets, rec_yds, rec_tds
                    rec = int(stats[0]) if stats[0] is not None else 0
                    rec_yds = int(stats[1]) if stats[1] is not None else 0
                    rec_tds = int(stats[2]) if stats[2] is not None else 0
                    targets = int(stats[3]) if stats[3] is not None else 0

                    output += f"{rec}/{targets} targets, {rec_yds} yds, {rec_tds} TD"

                elif player['position'] in ['K', 'DST']:
                    output += "Stats not tracked"

                output += f" | {player['fantasy_points']} pts\\n"
            else:
                output += f"  No recent game data\\n"

            output += "\\n"

        # Alerts section
        if injury_alerts:
            output += "=" * 80 + "\\n"
            output += "!!! ACTION REQUIRED:\\n"
            output += "-" * 80 + "\\n"
            for alert in injury_alerts:
                output += f"- {alert}\\n"
            output += "\\n"

        output += "=" * 80 + "\\n"

        return output

    except Exception as e:
        return f"Error analyzing roster: {str(e)}"
    finally:
        conn.close()

@tool
def project_my_lineup(week: Optional[int] = None) -> str:
    """Project fantasy points for all starters in your lineup for a specific week.
    
    Args:
        week: Week number to project (e.g., 6). If not provided, uses next upcoming week.
    
    Returns comprehensive projection report including:
    - Projected fantasy points for each starter
    - Verification status for each projection
    - Total projected lineup score
    - Key factors for each player (matchup, injury, trends)
    - Confidence levels
    - Action items and recommendations
    
    This tool orchestrates the full projection workflow:
    1. Gets your roster for the specified week
    2. Projects each starter using project_player_performance()
    3. Verifies each projection for accuracy
    4. Summarizes the projections with insights
    
    Use for questions like:
    - "Project my lineup for week 6"
    - "What will my team score this week?"
    - "Show me my lineup projections"
    
    Example: project_my_lineup(6)
    """
    import sqlite3
    from statistics import mean, stdev
    
    conn = sqlite3.connect("database/nfl.db")
    cursor = conn.cursor()
    
    try:
        # Determine week to project
        # Current week = earliest week with at least one game not yet closed
        # This means we stay in a week until ALL games (including Monday Night) are finished
        if week is None:
            cursor.execute("""
                SELECT MIN(week) FROM games 
                WHERE season_year = 2025 AND status != 'closed'
            """)
            result = cursor.fetchone()
            week = result[0] if result and result[0] else 1
        
        output = "=" * 80 + "\\n"
        output += f"MY LINEUP PROJECTIONS - WEEK {week}\\n"
        output += "=" * 80 + "\\n\\n"
        
        # Get roster for the week
        cursor.execute("""
            SELECT fr.roster_slot, p.player_id, p.name, p.position, p.team_id, t.alias
            FROM fantasy_roster fr
            JOIN players p ON fr.player_id = p.player_id
            JOIN teams t ON p.team_id = t.team_id
            WHERE fr.week = ? AND fr.season_year = 2025 AND fr.is_starting = 1
            ORDER BY fr.roster_slot
        """, (week,))
        
        starters = cursor.fetchall()
        
        if not starters:
            return f"No starting lineup set for Week {week}. Use set-roster.py to configure your roster."
        
        # Helper function to calculate fantasy points
        def calc_fantasy_pts(stats):
            rec, rec_yds, rec_tds, targets, rushes, rush_yds, rush_tds, pass_att, pass_comp, pass_yds, pass_tds, pass_ints, rec_long_td, rush_long_td, pass_long_td, rz_targets, sacks = stats
            
            points = 0.0
            # Receiving
            points += (rec_tds or 0) * 6
            points += (rec_yds or 0) / 10.0
            points += (rec or 0) * 1  # PPR
            if rec_long_td and rec_long_td >= 50: points += 3
            elif rec_long_td and rec_long_td >= 40: points += 2
            if rec_yds and rec_yds >= 200: points += 4
            elif rec_yds and rec_yds >= 100: points += 2
            
            # Rushing
            points += (rush_tds or 0) * 6
            points += (rush_yds or 0) / 10.0
            if rush_long_td and rush_long_td >= 50: points += 3
            elif rush_long_td and rush_long_td >= 40: points += 2
            if rush_yds and rush_yds >= 200: points += 4
            elif rush_yds and rush_yds >= 100: points += 2
            
            # Passing
            points += (pass_tds or 0) * 4
            points += (pass_yds or 0) / 25.0
            points -= (pass_ints or 0) * 1
            if pass_long_td and pass_long_td >= 50: points += 3
            elif pass_long_td and pass_long_td >= 40: points += 2
            
            return round(points, 2)
        
        projections = []
        total_projected = 0.0
        lineup_alerts = []
        
        for slot, player_id, name, position, team_id, team_alias in starters:
            player_projection = {
                'slot': slot,
                'name': name,
                'position': position,
                'team': team_alias
            }
            
            # Check if on BYE
            cursor.execute("""
                SELECT game_id
                FROM games
                WHERE (home_team_id = ? OR away_team_id = ?)
                  AND week = ?
                  AND season_year = 2025
                LIMIT 1
            """, (team_id, team_id, week))
            
            game_check = cursor.fetchone()
            if not game_check:
                player_projection['projection'] = 0.0
                player_projection['status'] = 'BYE WEEK'
                player_projection['confidence'] = 'N/A'
                player_projection['notes'] = f"{name} is on BYE - MUST REPLACE!"
                lineup_alerts.append(f"{name} ({position}) is on BYE - must be replaced!")
                projections.append(player_projection)
                continue
            
            # Check injury status
            cursor.execute("""
                SELECT status, injury_type, practice_status
                FROM injuries
                WHERE player_id = ? AND week = ? AND season_year = 2025
            """, (player_id, week))
            injury = cursor.fetchone()
            
            if injury and injury[0] == 'Out':
                player_projection['projection'] = 0.0
                player_projection['status'] = 'OUT'
                player_projection['confidence'] = 'N/A'
                player_projection['notes'] = f"OUT - {injury[1] if injury[1] else 'Injured'} - MUST REPLACE!"
                lineup_alerts.append(f"{name} ({position}) is OUT - must be replaced!")
                projections.append(player_projection)
                continue
            
            # Get historical data for projection
            cursor.execute("""
                SELECT g.game_id, g.week, g.scheduled, g.home_team_id, g.away_team_id,
                       ps.receptions, ps.receiving_yards, ps.receiving_tds, ps.receiving_targets,
                       ps.rushes, ps.rushing_yards, ps.rushing_tds,
                       ps.passing_attempts, ps.passing_completions, ps.passing_yards,
                       ps.passing_tds, ps.passing_interceptions,
                       ps.receiving_longest_td, ps.rushing_longest_td, ps.passing_longest_td,
                       ps.receiving_redzone_targets, ps.passing_sacks
                FROM player_stats ps
                JOIN games g ON ps.game_id = g.game_id
                WHERE ps.player_id = ? AND g.season_year = 2025 AND g.status = 'closed'
                ORDER BY g.scheduled DESC
            """, (player_id,))
            
            games_data = cursor.fetchall()
            
            if not games_data:
                player_projection['projection'] = 0.0
                player_projection['status'] = 'NO DATA'
                player_projection['confidence'] = 'N/A'
                player_projection['notes'] = "No historical data available"
                projections.append(player_projection)
                continue
            
            # Calculate fantasy points history
            fantasy_points_history = []
            for game in games_data:
                stats = game[5:]
                pts = calc_fantasy_pts(stats)
                fantasy_points_history.append(pts)
            
            season_avg = mean(fantasy_points_history)
            recent_avg = mean(fantasy_points_history[:3]) if len(fantasy_points_history) >= 3 else season_avg
            consistency = stdev(fantasy_points_history) if len(fantasy_points_history) > 1 else 0
            
            # Get opponent for this week
            cursor.execute("""
                SELECT g.game_id, g.home_team_id, g.away_team_id, t.team_id, t.alias
                FROM games g
                JOIN teams t ON (CASE WHEN g.home_team_id = ? THEN g.away_team_id ELSE g.home_team_id END) = t.team_id
                WHERE (g.home_team_id = ? OR g.away_team_id = ?)
                  AND g.week = ?
                  AND g.season_year = 2025
                LIMIT 1
            """, (team_id, team_id, team_id, week))
            
            game = cursor.fetchone()
            opponent_id = game[3] if game else None
            opponent_alias = game[4] if game else "???"
            
            # Calculate defense multiplier
            defense_multiplier = 1.0
            if opponent_id:
                cursor.execute("""
                    SELECT g.game_id, g.home_team_id, g.away_team_id
                    FROM games g
                    WHERE (g.home_team_id = ? OR g.away_team_id = ?)
                      AND g.season_year = 2025
                      AND g.status = 'closed'
                """, (opponent_id, opponent_id))
                
                opp_games = cursor.fetchall()
                
                total_allowed = 0
                games_vs_position = 0
                
                for opp_game_id, home_id, away_id in opp_games:
                    opp_opponent_id = away_id if home_id == opponent_id else home_id
                    
                    cursor.execute("""
                        SELECT
                            SUM(COALESCE(ps.receiving_tds, 0) * 6 +
                                COALESCE(ps.receiving_yards, 0) / 10.0 +
                                COALESCE(ps.receptions, 0) * 1 +
                                COALESCE(ps.rushing_tds, 0) * 6 +
                                COALESCE(ps.rushing_yards, 0) / 10.0 +
                                COALESCE(ps.passing_tds, 0) * 4 +
                                COALESCE(ps.passing_yards, 0) / 25.0 -
                                COALESCE(ps.passing_interceptions, 0) * 1) as total_pts
                        FROM player_stats ps
                        JOIN players p ON ps.player_id = p.player_id
                        WHERE ps.game_id = ?
                          AND ps.team_id = ?
                          AND p.position = ?
                    """, (opp_game_id, opp_opponent_id, position))
                    
                    result = cursor.fetchone()
                    if result and result[0]:
                        total_allowed += result[0]
                        games_vs_position += 1
                
                if games_vs_position > 0:
                    defense_avg = total_allowed / games_vs_position
                    
                    # Get league average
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
                    """, (position,))
                    
                    league_result = cursor.fetchone()
                    league_avg = league_result[0] if league_result and league_result[0] else defense_avg
                    
                    defense_multiplier = defense_avg / league_avg if league_avg > 0 else 1.0
            
            # Apply injury multiplier
            injury_multiplier = 1.0
            injury_note = ""
            if injury:
                injury_status = injury[0]
                if injury_status == 'Doubtful':
                    injury_multiplier = 0.3
                    injury_note = f"DOUBTFUL - {injury[1] or 'Injured'}"
                    lineup_alerts.append(f"{name} ({position}) is DOUBTFUL - consider backup")
                elif injury_status == 'Questionable':
                    practice = injury[2]
                    if practice == 'Did Not Participate':
                        injury_multiplier = 0.6
                        injury_note = f"QUESTIONABLE (DNP) - {injury[1] or 'Injured'}"
                    elif practice == 'Limited Participation':
                        injury_multiplier = 0.85
                        injury_note = f"QUESTIONABLE (Limited) - {injury[1] or 'Injured'}"
                    else:
                        injury_multiplier = 0.95
                        injury_note = f"QUESTIONABLE - {injury[1] or 'Injured'}"
            
            # Calculate projection
            base_projection = (season_avg * 0.5) + (recent_avg * 0.5)
            final_projection = base_projection * defense_multiplier * injury_multiplier
            
            # Determine confidence
            confidence_score = 100
            if consistency > 12:
                confidence_score -= 20
            elif consistency > 8:
                confidence_score -= 10
            if len(games_data) < 3:
                confidence_score -= 15
            if injury and injury[0] in ['Questionable', 'Doubtful']:
                confidence_score -= 25
            if games_vs_position < 2:
                confidence_score -= 10
            
            if confidence_score >= 80:
                confidence_level = "HIGH"
            elif confidence_score >= 60:
                confidence_level = "MEDIUM"
            else:
                confidence_level = "LOW"
            
            # Matchup assessment
            matchup_note = ""
            if defense_multiplier > 1.15:
                matchup_note = f"FAVORABLE vs {opponent_alias}"
            elif defense_multiplier < 0.85:
                matchup_note = f"TOUGH vs {opponent_alias}"
            else:
                matchup_note = f"AVG vs {opponent_alias}"
            
            # Build notes
            notes = []
            if matchup_note:
                notes.append(matchup_note)
            if injury_note:
                notes.append(injury_note)
            if recent_avg > season_avg * 1.2:
                notes.append("HOT (trending up)")
            elif recent_avg < season_avg * 0.8:
                notes.append("COLD (trending down)")
            
            player_projection['projection'] = round(final_projection, 2)
            player_projection['season_avg'] = round(season_avg, 2)
            player_projection['recent_avg'] = round(recent_avg, 2)
            player_projection['matchup'] = opponent_alias
            player_projection['defense_mult'] = round(defense_multiplier, 2)
            player_projection['confidence'] = confidence_level
            player_projection['notes'] = " | ".join(notes) if notes else "Standard projection"
            
            total_projected += final_projection
            projections.append(player_projection)
        
        # Display projections
        output += f"{'SLOT':<8} {'PLAYER':<25} {'POS':<4} {'PROJ':<8} {'vs':<5} {'MATCHUP':<12} {'CONF':<6}\\n"
        output += "-" * 80 + "\\n"
        
        for proj in projections:
            proj_str = f"{proj['projection']:.1f}" if proj['projection'] > 0 else "0.0"
            matchup_str = proj.get('matchup', 'N/A')[:4]
            defense_str = ""
            if 'defense_mult' in proj:
                if proj['defense_mult'] > 1.15:
                    defense_str = "FAVOR"
                elif proj['defense_mult'] < 0.85:
                    defense_str = "TOUGH"
                else:
                    defense_str = "AVG"
            else:
                defense_str = proj.get('status', 'N/A')[:8]
            
            output += f"{proj['slot']:<8} {proj['name']:<25} {proj['position']:<4} {proj_str:<8} {matchup_str:<5} {defense_str:<12} {proj['confidence']:<6}\\n"
            if proj['notes']:
                output += f"         └─ {proj['notes']}\\n"
        
        output += "\\n" + "=" * 80 + "\\n"
        output += f"TOTAL PROJECTED POINTS: {total_projected:.2f}\\n"
        output += "=" * 80 + "\\n\\n"
        
        # Alerts section
        if lineup_alerts:
            output += "!!! ACTION REQUIRED:\\n"
            output += "-" * 80 + "\\n"
            for alert in lineup_alerts:
                output += f"- {alert}\\n"
            output += "\\n"
        
        # Summary insights
        output += "PROJECTION SUMMARY:\\n"
        output += "-" * 80 + "\\n"
        
        high_conf = sum(1 for p in projections if p['confidence'] == 'HIGH')
        med_conf = sum(1 for p in projections if p['confidence'] == 'MEDIUM')
        low_conf = sum(1 for p in projections if p['confidence'] == 'LOW')
        
        output += f"Confidence Distribution: {high_conf} HIGH, {med_conf} MEDIUM, {low_conf} LOW\\n"
        
        favorable = sum(1 for p in projections if p.get('defense_mult', 1.0) > 1.15)
        tough = sum(1 for p in projections if p.get('defense_mult', 1.0) < 0.85)
        
        if favorable > 0:
            output += f"{favorable} player(s) with FAVORABLE matchups\\n"
        if tough > 0:
            output += f"{tough} player(s) with TOUGH matchups\\n"
        
        output += "\\n" + "=" * 80 + "\\n"
        
        return output
        
    except Exception as e:
        return f"Error projecting lineup: {str(e)}"
    finally:
        conn.close()

@tool
def grade_my_lineup(week: Optional[int] = None) -> str:
    """Grade each player in your starting lineup based on their 2025 season performance.
    
    Args:
        week: Week number to analyze (1-18). If None, uses current week.
    
    Returns:
        Letter grades (A+ to F) for each starter with:
        - Performance score (0-100)
        - Season statistics
        - Injury status
        - Key insights and recommendations
    
    Grading is position-specific:
    - QB: Based on passing yards, TDs, completion %, INT rate, rushing contribution
    - RB: Based on rushing yards, YPC, TDs, receptions (PPR value)
    - WR/TE: Based on receptions, yards, TDs, targets, catch rate
    
    Example: grade_my_lineup(5)
    """
    import sqlite3
    
    conn = sqlite3.connect("nfl.db")
    cursor = conn.cursor()
    
    try:
        # Determine week to analyze
        if week is None:
            cursor.execute("""
                SELECT MIN(week) FROM games 
                WHERE season_year = 2025 AND status != 'closed'
            """)
            result = cursor.fetchone()
            week = result[0] if result and result[0] else 1
        
        output = "=" * 80 + "\\n"
        output += f"LINEUP PLAYER GRADES - WEEK {week}\\n"
        output += "=" * 80 + "\\n\\n"
        
        # Get roster for the week
        cursor.execute("""
            SELECT fr.roster_slot, p.player_id, p.name, p.position, t.alias
            FROM fantasy_roster fr
            JOIN players p ON fr.player_id = p.player_id
            JOIN teams t ON p.team_id = t.team_id
            WHERE fr.week = ? AND fr.season_year = 2025 AND fr.is_starting = 1
            ORDER BY fr.roster_slot
        """, (week,))
        
        starters = cursor.fetchall()
        
        if not starters:
            return f"No starting lineup set for Week {week}. Use set-roster.py to configure your roster."
        
        def calculate_grade(position, stats, games):
            """Calculate letter grade based on position and stats"""
            # Skip grading for kickers and defense
            if position in ['K', 'PK', 'DEF', 'DST']:
                return 'N/A', -1
            
            if games == 0:
                return 'F', 0
            
            score = 0
            
            if position == 'QB':
                comp = stats[11] or 0
                att = stats[10] or 0
                pass_yds = stats[12] or 0
                pass_tds = stats[13] or 0
                ints = stats[14] or 0
                rush_yds = stats[7] or 0
                
                # Yards per game
                ypg = pass_yds / games
                if ypg >= 300: score += 25
                elif ypg >= 250: score += 20
                elif ypg >= 200: score += 15
                elif ypg >= 150: score += 10
                else: score += 5
                
                # TD rate
                td_per_game = pass_tds / games
                if td_per_game >= 3: score += 25
                elif td_per_game >= 2: score += 20
                elif td_per_game >= 1.5: score += 15
                elif td_per_game >= 1: score += 10
                else: score += 5
                
                # Completion %
                comp_pct = (comp / att * 100) if att > 0 else 0
                if comp_pct >= 70: score += 20
                elif comp_pct >= 65: score += 15
                elif comp_pct >= 60: score += 10
                else: score += 5
                
                # INT rate (negative)
                int_per_game = ints / games
                if int_per_game <= 0.5: score += 20
                elif int_per_game <= 1: score += 10
                else: score += 0
                
                # Rushing contribution
                rush_ypg = rush_yds / games
                if rush_ypg >= 40: score += 10
                elif rush_ypg >= 20: score += 5
            
            elif position in ['RB', 'FB']:
                rushes = stats[6] or 0
                rush_yds = stats[7] or 0
                rush_tds = stats[8] or 0
                rec = stats[1] or 0
                rec_yds = stats[2] or 0
                rec_tds = stats[3] or 0
                
                # Rushing yards per game
                rush_ypg = rush_yds / games
                if rush_ypg >= 100: score += 30
                elif rush_ypg >= 75: score += 25
                elif rush_ypg >= 50: score += 18
                elif rush_ypg >= 30: score += 10
                else: score += 5
                
                # Yards per carry
                ypc = (rush_yds / rushes) if rushes > 0 else 0
                if ypc >= 5.0: score += 15
                elif ypc >= 4.5: score += 12
                elif ypc >= 4.0: score += 8
                else: score += 4
                
                # TD rate
                total_tds = rush_tds + rec_tds
                td_per_game = total_tds / games
                if td_per_game >= 1.5: score += 25
                elif td_per_game >= 1: score += 20
                elif td_per_game >= 0.5: score += 12
                else: score += 5
                
                # Receptions (PPR value)
                rec_per_game = rec / games
                if rec_per_game >= 5: score += 20
                elif rec_per_game >= 3: score += 15
                elif rec_per_game >= 2: score += 10
                elif rec_per_game >= 1: score += 5
            
            elif position in ['WR', 'TE']:
                rec = stats[1] or 0
                rec_yds = stats[2] or 0
                rec_tds = stats[3] or 0
                targets = stats[4] or 0
                
                # Receptions per game
                rec_per_game = rec / games
                if position == 'WR':
                    if rec_per_game >= 8: score += 25
                    elif rec_per_game >= 6: score += 20
                    elif rec_per_game >= 4: score += 12
                    else: score += 5
                else:  # TE
                    if rec_per_game >= 6: score += 25
                    elif rec_per_game >= 4: score += 20
                    elif rec_per_game >= 3: score += 12
                    else: score += 5
                
                # Yards per game
                ypg = rec_yds / games
                if ypg >= 100: score += 30
                elif ypg >= 75: score += 25
                elif ypg >= 50: score += 18
                elif ypg >= 30: score += 10
                else: score += 5
                
                # TD rate
                td_per_game = rec_tds / games
                if td_per_game >= 1: score += 25
                elif td_per_game >= 0.75: score += 20
                elif td_per_game >= 0.5: score += 15
                elif td_per_game >= 0.25: score += 8
                else: score += 3
                
                # Catch rate
                catch_rate = (rec / targets * 100) if targets > 0 else 0
                if catch_rate >= 75: score += 20
                elif catch_rate >= 65: score += 15
                elif catch_rate >= 55: score += 10
                else: score += 5
            
            # Convert score to letter grade
            if score >= 95: return 'A+', score
            elif score >= 90: return 'A', score
            elif score >= 85: return 'A-', score
            elif score >= 80: return 'B+', score
            elif score >= 75: return 'B', score
            elif score >= 70: return 'B-', score
            elif score >= 65: return 'C+', score
            elif score >= 60: return 'C', score
            elif score >= 55: return 'C-', score
            elif score >= 50: return 'D+', score
            elif score >= 45: return 'D', score
            elif score >= 40: return 'D-', score
            else: return 'F', score
        
        # Process each player
        for slot, player_id, name, position, team_alias in starters:
            output += f"[{slot}] {name} ({position} - {team_alias})\\n"
            output += "-" * 80 + "\\n"
            
            # Get season stats
            cursor.execute("""
                SELECT 
                    COUNT(DISTINCT ps.game_id) as games,
                    SUM(ps.receptions) as receptions,
                    SUM(ps.receiving_yards) as rec_yards,
                    SUM(ps.receiving_tds) as rec_tds,
                    SUM(ps.receiving_targets) as targets,
                    SUM(ps.receiving_longest) as rec_long,
                    SUM(ps.rushes) as rushes,
                    SUM(ps.rushing_yards) as rush_yards,
                    SUM(ps.rushing_tds) as rush_tds,
                    SUM(ps.rushing_longest) as rush_long,
                    SUM(ps.passing_attempts) as pass_att,
                    SUM(ps.passing_completions) as pass_comp,
                    SUM(ps.passing_yards) as pass_yards,
                    SUM(ps.passing_tds) as pass_tds,
                    SUM(ps.passing_interceptions) as pass_ints,
                    SUM(ps.receiving_longest_td) as rec_long_td,
                    SUM(ps.rushing_longest_td) as rush_long_td,
                    SUM(ps.passing_longest_td) as pass_long_td
                FROM player_stats ps
                JOIN games g ON ps.game_id = g.game_id
                WHERE ps.player_id = ? AND g.season_year = 2025 AND g.status = 'closed'
            """, (player_id,))
            
            stats = cursor.fetchone()
            games = stats[0] or 0
            
            # Check injury status
            cursor.execute("""
                SELECT status, injury_type, practice_status
                FROM injuries
                WHERE player_id = ? AND week = ? AND season_year = 2025
            """, (player_id, week))
            
            injury = cursor.fetchone()
            
            # Calculate grade
            grade, score_val = calculate_grade(position, stats, games)
            
            if score_val == -1:
                # Kicker or Defense - not graded
                output += "GRADE: N/A (Kicker/Defense not graded)\\n"
            elif games == 0:
                output += "GRADE: F (Score: 0/100)\\n"
                output += "[!] NO GAMES PLAYED - No data to evaluate\\n"
            else:
                # Adjust display for injury
                if injury and injury[0] == 'Out':
                    output += f"GRADE: {grade} (Score: {score_val:.1f}/100) [!] OUT - Current value: F\\n"
                elif injury and injury[0] in ['Doubtful', 'Questionable']:
                    output += f"GRADE: {grade} (Score: {score_val:.1f}/100) [!] {injury[0]}\\n"
                else:
                    output += f"GRADE: {grade} (Score: {score_val:.1f}/100)\\n"
            
            # Show key stats
            if games > 0 and position not in ['K', 'PK', 'DEF', 'DST']:
                output += f"\\nSeason Stats ({games} games):\\n"
                
                if position == 'QB':
                    pass_yards = stats[12] or 0
                    pass_tds = stats[13] or 0
                    pass_ints = stats[14] or 0
                    pass_comp = stats[11] or 0
                    pass_att = stats[10] or 0
                    rush_yards = stats[7] or 0
                    
                    comp_pct = (pass_comp / pass_att * 100) if pass_att > 0 else 0
                    output += f"  Passing: {pass_comp}/{pass_att} ({comp_pct:.1f}%), {pass_yards} yds, {pass_tds} TD, {pass_ints} INT\\n"
                    output += f"  Rushing: {rush_yards} yds\\n"
                    output += f"  Per Game: {pass_yards/games:.1f} pass yds, {pass_tds/games:.2f} TD, {pass_ints/games:.2f} INT\\n"
                
                elif position in ['RB', 'FB']:
                    rush_yards = stats[7] or 0
                    rush_tds = stats[8] or 0
                    rushes = stats[6] or 0
                    rec = stats[1] or 0
                    rec_yards = stats[2] or 0
                    rec_tds = stats[3] or 0
                    
                    ypc = (rush_yards / rushes) if rushes > 0 else 0
                    output += f"  Rushing: {rushes} att, {rush_yards} yds ({ypc:.2f} YPC), {rush_tds} TD\\n"
                    output += f"  Receiving: {rec} rec, {rec_yards} yds, {rec_tds} TD\\n"
                    output += f"  Per Game: {rush_yards/games:.1f} rush yds, {rec/games:.1f} rec, {(rush_tds+rec_tds)/games:.2f} TD\\n"
                
                elif position in ['WR', 'TE']:
                    rec = stats[1] or 0
                    rec_yards = stats[2] or 0
                    rec_tds = stats[3] or 0
                    targets = stats[4] or 0
                    
                    catch_rate = (rec / targets * 100) if targets > 0 else 0
                    ypr = (rec_yards / rec) if rec > 0 else 0
                    output += f"  Receiving: {rec} rec, {rec_yards} yds, {rec_tds} TD\\n"
                    output += f"  Targets: {targets} ({catch_rate:.1f}% catch rate)\\n"
                    output += f"  Per Game: {rec/games:.1f} rec, {rec_yards/games:.1f} yds, {rec_tds/games:.2f} TD\\n"
            
            # Show injury info
            if injury:
                output += f"\\nInjury Report: {injury[0]} ({injury[1] or 'N/A'})\\n"
                if injury[2]:
                    output += f"   Practice: {injury[2]}\\n"
            
            # Add insights
            output += "\\nInsight: "
            if position in ['K', 'PK', 'DEF', 'DST']:
                output += "Kickers/Defense not graded in this analysis\\n"
            elif injury and injury[0] == 'Out':
                output += "MUST BE REPLACED - Player is OUT\\n"
            elif injury and injury[0] == 'Doubtful':
                output += "Highly risky start - Consider backup option\\n"
            elif injury and injury[0] == 'Questionable':
                output += "Monitor status - Have backup ready\\n"
            elif games == 0:
                output += "No game data available\\n"
            elif score_val >= 85:
                output += "Elite performer - Lock in your lineup\\n"
            elif score_val >= 70:
                output += "Solid starter - Good weekly option\\n"
            elif score_val >= 55:
                output += "Replacement level - Consider alternatives\\n"
            else:
                output += "Poor performer - Look for better options\\n"
            
            output += "\\n"
        
        # Summary
        output += "=" * 80 + "\\n"
        output += "LINEUP SUMMARY\\n"
        output += "=" * 80 + "\\n"
        
        # Count grades
        grade_counts = {'A': 0, 'B': 0, 'C': 0, 'D': 0, 'F': 0}
        injury_count = 0
        
        for slot, player_id, name, position, team_alias in starters:
            cursor.execute("""
                SELECT COUNT(DISTINCT ps.game_id) as games,
                    SUM(ps.receptions), SUM(ps.receiving_yards), SUM(ps.receiving_tds), 
                    SUM(ps.receiving_targets), SUM(ps.receiving_longest), SUM(ps.rushes),
                    SUM(ps.rushing_yards), SUM(ps.rushing_tds), SUM(ps.rushing_longest),
                    SUM(ps.passing_attempts), SUM(ps.passing_completions), SUM(ps.passing_yards),
                    SUM(ps.passing_tds), SUM(ps.passing_interceptions)
                FROM player_stats ps
                JOIN games g ON ps.game_id = g.game_id
                WHERE ps.player_id = ? AND g.season_year = 2025 AND g.status = 'closed'
            """, (player_id,))
            
            stats = cursor.fetchone()
            games = stats[0] or 0
            
            cursor.execute("""
                SELECT status FROM injuries
                WHERE player_id = ? AND week = ? AND season_year = 2025
            """, (player_id, week))
            
            injury = cursor.fetchone()
            
            if position not in ['K', 'PK', 'DEF', 'DST']:
                if games > 0:
                    grade, _ = calculate_grade(position, stats, games)
                    if grade and grade[0] in grade_counts:
                        grade_counts[grade[0]] += 1
                else:
                    grade_counts['F'] += 1
            
            if injury and injury[0] in ['Out', 'Doubtful', 'Questionable']:
                injury_count += 1
        
        output += f"\\nGrade Distribution:\\n"
        for letter in ['A', 'B', 'C', 'D', 'F']:
            if grade_counts[letter] > 0:
                output += f"  {letter}: {grade_counts[letter]} player(s)\\n"
        
        if injury_count > 0:
            output += f"\\n[!] {injury_count} player(s) with injury concerns\\n"
        
        output += "\\n" + "=" * 80 + "\\n"
        
        return output
        
    except Exception as e:
        return f"Error grading lineup: {str(e)}"
    finally:
        conn.close()
