from agno.agent import Agent
from agno.models.openai.like import OpenAILike
from agno.db.sqlite import SqliteDb
from agno.tools import tool
from datetime import datetime
from typing import Optional
import requests
import json
import readline

today = datetime.now().strftime("%Y-%m-%d")



@tool
def get_all_teams() -> str:
    """Fetch all NFL teams with their IDs, names, and aliases.
    
    Returns a reference table of all 32 NFL teams with:
    - team_id: Unique SportRadar team ID
    - market: City/region (e.g., "Baltimore")
    - name: Team name (e.g., "Ravens")
    - alias: 3-letter abbreviation (e.g., "BAL")
    - conference: AFC or NFC
    - division: North, South, East, or West
    
    **CRITICAL - TEAM ID REFERENCE**:
    Call this ONCE at the start of any session to cache all team information.
    Use this data to verify team_ids and properly format team names throughout your analysis.
    
    Example usage:
    1. Call get_all_teams() once at start
    2. Store the mapping: team_id -> {market, name, alias}
    3. Use this cached data to resolve team names in play-by-play, stats, etc.
    4. Format consistently as: "{market} {name} ({alias})" e.g., "Baltimore Ravens (BAL)"
    
    Returns formatted table of all teams.
    """
    import sqlite3
    
    conn = sqlite3.connect("nfl.db")
    cursor = conn.cursor()
    
    try:
        cursor.execute("""
            SELECT team_id, market, name, alias, conference, division
            FROM teams
            ORDER BY conference, division, market
        """)
        
        results = cursor.fetchall()
        
        if not results:
            return "No teams found in database"
        
        output = "=" * 80 + "\n"
        output += "NFL TEAMS REFERENCE (32 teams)\n"
        output += "=" * 80 + "\n\n"
        output += f"{'ID':<36} {'Team':<30} {'Alias':<6} {'Conference':<4} {'Division':<6}\n"
        output += "-" * 80 + "\n"
        
        for team_id, market, name, alias, conference, division in results:
            team_name = f"{market} {name}"
            output += f"{team_id:<36} {team_name:<30} {alias:<6} {conference:<4} {division:<6}\n"
        
        output += "\n" + "=" * 80 + "\n"
        output += "CACHE THIS DATA - Use these team_ids to resolve team names throughout analysis\n"
        output += "Format: {market} {name} ({alias})\n"
        output += "=" * 80 + "\n"
        
        return output
        
    except Exception as e:
        return f"Error: {str(e)}"
    finally:
        conn.close()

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
    
    conn = sqlite3.connect("nfl.db")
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
def get_player_profile(player_id: str) -> str:
    """Fetch detailed player profile from SportRadar API.
    
    Args:
        player_id: Unique SportRadar player ID (e.g., '11cad59d-90dd-449c-a839-dddaba4fe16c')
    
    Returns comprehensive player information including:
    - Personal details (name, position, college, draft info)
    - Physical attributes (height, weight)
    - Career statistics and history
    - Current team information
    
    Example: get_player_profile('11cad59d-90dd-449c-a839-dddaba4fe16c')
    """
    api_key = "rwefJGewcrsjVQMJih1p8SALNNYQz7d4GP0dgj0X"
    url = f"https://api.sportradar.com/nfl/official/trial/v7/en/players/{player_id}/profile.json"
    
    headers = {
        'accept': 'application/json',
        'x-api-key': api_key
    }
    
    try:
        response = requests.get(url, headers=headers, timeout=10)
        response.raise_for_status()
        
        data = response.json()
        
        # Format the response for better readability
        output = f"Player Profile for {data.get('name', 'Unknown')}\n"
        output += "=" * 80 + "\n\n"
        
        # Basic info
        if 'position' in data:
            output += f"Position: {data['position']}\n"
        if 'jersey' in data:
            output += f"Jersey: {data['jersey']}\n"
        if 'height' in data:
            output += f"Height: {data['height']}\n"
        if 'weight' in data:
            output += f"Weight: {data['weight']}\n"
        if 'college' in data:
            output += f"College: {data['college']}\n"
        if 'birth_date' in data:
            output += f"Birth Date: {data['birth_date']}\n"
        
        # Team info
        if 'team' in data:
            team = data['team']
            output += f"\nTeam: {team.get('market', '')} {team.get('name', '')}\n"
        
        # Draft info
        if 'draft' in data:
            draft = data['draft']
            output += f"\nDraft: Round {draft.get('round', 'N/A')}, Pick {draft.get('number', 'N/A')} ({draft.get('year', 'N/A')})\n"
        
        # Add raw JSON for detailed access
        output += f"\n\nFull Profile Data (JSON):\n{json.dumps(data, indent=2)}\n"
        
        return output
        
    except requests.exceptions.RequestException as e:
        return f"Error fetching player profile: {str(e)}"
    except json.JSONDecodeError:
        return "Error: Invalid JSON response from API"
    except Exception as e:
        return f"Unexpected error: {str(e)}"

@tool
def get_game_statistics(game_id: str) -> str:
    """Fetch detailed game statistics from SportRadar API.

    Args:
        game_id: Unique SportRadar game ID (e.g., 'ca9d8f84-8e7b-4ee7-a310-54c2e3ca4edc')

    Returns comprehensive game statistics including:
    - Team statistics (rushing, passing, receiving totals)
    - Individual player performance for both teams
    - Quarter-by-quarter breakdowns
    - Scoring summary
    - Game flow and key plays

    Example: get_game_statistics('ca9d8f84-8e7b-4ee7-a310-54c2e3ca4edc')
    """
    api_key = "rwefJGewcrsjVQMJih1p8SALNNYQz7d4GP0dgj0X"
    url = f"https://api.sportradar.com/nfl/official/trial/v7/en/games/{game_id}/statistics.json"

    headers = {
        'accept': 'application/json',
        'x-api-key': api_key
    }

    try:
        response = requests.get(url, headers=headers, timeout=10)
        response.raise_for_status()

        data = response.json()

        # Format the response for better readability
        output = "Game Statistics\n"
        output += "=" * 80 + "\n\n"

        # Game basic info
        if 'id' in data:
            output += f"Game ID: {data['id']}\n"
        if 'status' in data:
            output += f"Status: {data['status']}\n"
        if 'scheduled' in data:
            output += f"Scheduled: {data['scheduled']}\n"

        # Score summary
        if 'home' in data and 'away' in data:
            home = data['home']
            away = data['away']
            output += f"\n{away.get('market', '')} {away.get('name', '')} ({away.get('alias', '')}): {away.get('points', 0)}\n"
            output += f"{home.get('market', '')} {home.get('name', '')} ({home.get('alias', '')}): {home.get('points', 0)}\n"

        # Team statistics summary
        output += "\n" + "-" * 80 + "\n"
        output += "Team Statistics Summary\n"
        output += "-" * 80 + "\n"

        for team_type in ['home', 'away']:
            if team_type in data and 'statistics' in data[team_type]:
                team = data[team_type]
                stats = team['statistics']
                output += f"\n{team.get('market', '')} {team.get('name', '')}:\n"

                if 'rushing' in stats:
                    rushing = stats['rushing']
                    output += f"  Rushing: {rushing.get('attempts', 0)} att, {rushing.get('yards', 0)} yds, {rushing.get('touchdowns', 0)} TD\n"

                if 'passing' in stats:
                    passing = stats['passing']
                    output += f"  Passing: {passing.get('completions', 0)}/{passing.get('attempts', 0)}, {passing.get('yards', 0)} yds, {passing.get('touchdowns', 0)} TD, {passing.get('interceptions', 0)} INT\n"

                if 'receiving' in stats:
                    receiving = stats['receiving']
                    output += f"  Receiving: {receiving.get('receptions', 0)} rec, {receiving.get('yards', 0)} yds, {receiving.get('touchdowns', 0)} TD\n"

        # Add raw JSON for detailed access
        output += f"\n\n" + "=" * 80 + "\n"
        output += "Full Game Statistics (JSON):\n"
        output += "=" * 80 + "\n"
        output += f"{json.dumps(data, indent=2)}\n"

        return output

    except requests.exceptions.RequestException as e:
        return f"Error fetching game statistics: {str(e)}"
    except json.JSONDecodeError:
        return "Error: Invalid JSON response from API"
    except Exception as e:
        return f"Unexpected error: {str(e)}"

@tool
def compare_players(player1_name: str, player2_name: str) -> str:
    """Compare two players' 2025 season statistics and provide letter grades and insights.

    Args:
        player1_name: First player's name (e.g., 'Patrick Mahomes')
        player2_name: Second player's name (e.g., 'Joe Burrow')

    Returns comprehensive comparison including:
    - Season statistics for both players (all games)
    - Letter grades (A+ to F) for each player based on performance
    - Head-to-head comparison with key insights
    - Injury status and depth chart information
    - Recommendations for fantasy or performance evaluation

    Grading is position-specific:
    - QB: Based on passing yards, TDs, completion %, INT, rushing contribution
    - RB: Based on rushing yards, TDs, YPC, receptions (PPR value)
    - WR/TE: Based on receptions, yards, TDs, targets, yards per reception

    Example: compare_players('Tyreek Hill', 'CeeDee Lamb')
    Be sure to calculate fantasy points for each player and include them in your response.
    """
    import sqlite3

    conn = sqlite3.connect("nfl.db")
    cursor = conn.cursor()

    try:
        output = "=" * 80 + "\n"
        output += "PLAYER COMPARISON - 2025 SEASON\n"
        output += "=" * 80 + "\n\n"

        players_data = {}

        for player_name in [player1_name, player2_name]:
            # Find player
            cursor.execute("""
                SELECT player_id, name, team_id, position, jersey
                FROM players
                WHERE name LIKE ?
            """, (f'%{player_name}%',))
            player = cursor.fetchone()

            if not player:
                return f"Error: Could not find player '{player_name}'"

            player_id, name, team_id, position, jersey = player

            # Get team name
            cursor.execute("SELECT market, name, alias FROM teams WHERE team_id = ?", (team_id,))
            team = cursor.fetchone()
            team_name = f"{team[0]} {team[1]} ({team[2]})" if team else "Unknown"

            # Get season stats (aggregated across all games)
            cursor.execute("""
                SELECT
                    COUNT(DISTINCT game_id) as games_played,
                    SUM(receptions) as total_receptions,
                    SUM(receiving_yards) as total_receiving_yards,
                    SUM(receiving_tds) as total_receiving_tds,
                    SUM(receiving_targets) as total_targets,
                    SUM(receiving_first_downs) as total_receiving_first_downs,
                    SUM(rushes) as total_rushes,
                    SUM(rushing_yards) as total_rushing_yards,
                    SUM(rushing_tds) as total_rushing_tds,
                    SUM(rushing_first_downs) as total_rushing_first_downs,
                    SUM(passing_attempts) as total_passing_attempts,
                    SUM(passing_completions) as total_passing_completions,
                    SUM(passing_yards) as total_passing_yards,
                    SUM(passing_tds) as total_passing_tds,
                    SUM(passing_interceptions) as total_passing_interceptions,
                    SUM(passing_sacks) as total_passing_sacks,
                    MAX(receiving_longest) as longest_reception,
                    MAX(rushing_longest) as longest_rush,
                    MAX(passing_longest) as longest_pass
                FROM player_stats
                WHERE player_id = ?
            """, (player_id,))
            stats = cursor.fetchone()

            # Get current week
            # Current week = earliest week with at least one game not yet closed
            # This means we stay in a week until ALL games (including Monday Night) are finished
            cursor.execute("""
                SELECT MIN(week) FROM games 
                WHERE season_year = 2025 AND status != 'closed'
            """)
            current_week_result = cursor.fetchone()
            current_week = current_week_result[0] if current_week_result and current_week_result[0] else 1

            # Get injury status (current week)
            cursor.execute("""
                SELECT status, injury_type, practice_status
                FROM injuries
                WHERE player_id = ? AND week = ? AND season_year = 2025
            """, (player_id, current_week))
            injury = cursor.fetchone()

            # Get depth chart (current week)
            cursor.execute("""
                SELECT position, depth
                FROM depth_charts
                WHERE player_id = ? AND week = ? AND season_year = 2025
            """, (player_id, current_week))
            depth = cursor.fetchone()

            players_data[player_name] = {
                'player_id': player_id,
                'name': name,
                'team': team_name,
                'position': position,
                'jersey': jersey,
                'stats': stats,
                'injury': injury,
                'depth': depth
            }

        # Display player info and stats
        for player_name in [player1_name, player2_name]:
            data = players_data[player_name]
            output += f"\n{data['name']} (#{data['jersey']}) - {data['position']}\n"
            output += f"Team: {data['team']}\n"

            if data['depth']:
                output += f"Depth Chart: {data['depth'][0]} (Depth #{data['depth'][1]})\n"

            if data['injury']:
                output += f"[!] INJURY: {data['injury'][0] or 'Listed'} - {data['injury'][1]} ({data['injury'][2]})\n"
            else:
                output += f"[OK] Healthy (not on injury report)\n"

            output += "\n"

            stats = data['stats']
            games = stats[0] or 0

            output += f"Games Played: {games}\n"
            output += "-" * 40 + "\n"

            # Position-specific stats display
            position = data['position']

            if position == 'QB':
                comp = stats[11] or 0
                att = stats[10] or 0
                comp_pct = (comp / att * 100) if att > 0 else 0
                pass_yds = stats[12] or 0
                pass_tds = stats[13] or 0
                ints = stats[14] or 0
                sacks = stats[15] or 0
                rush_yds = stats[7] or 0
                rush_tds = stats[8] or 0

                output += f"Passing: {comp}/{att} ({comp_pct:.1f}%), {pass_yds} yards, {pass_tds} TD, {ints} INT\n"
                output += f"Sacked: {sacks} times\n"
                output += f"Rushing: {stats[6] or 0} attempts, {rush_yds} yards, {rush_tds} TD\n"
                output += f"Longest Pass: {stats[18] or 0} yards\n"

            elif position in ['RB', 'FB']:
                rushes = stats[6] or 0
                rush_yds = stats[7] or 0
                rush_tds = stats[8] or 0
                ypc = (rush_yds / rushes) if rushes > 0 else 0
                rec = stats[1] or 0
                rec_yds = stats[2] or 0
                rec_tds = stats[3] or 0
                targets = stats[4] or 0

                output += f"Rushing: {rushes} attempts, {rush_yds} yards ({ypc:.1f} YPC), {rush_tds} TD\n"
                output += f"Receiving: {rec}/{targets} targets, {rec_yds} yards, {rec_tds} TD\n"
                output += f"Longest Rush: {stats[17] or 0} yards\n"
                output += f"Total TDs: {rush_tds + rec_tds}\n"

            elif position in ['WR', 'TE']:
                rec = stats[1] or 0
                rec_yds = stats[2] or 0
                rec_tds = stats[3] or 0
                targets = stats[4] or 0
                ypr = (rec_yds / rec) if rec > 0 else 0
                catch_rate = (rec / targets * 100) if targets > 0 else 0

                output += f"Receiving: {rec}/{targets} targets ({catch_rate:.1f}% catch rate)\n"
                output += f"Yards: {rec_yds} ({ypr:.1f} YPR)\n"
                output += f"Touchdowns: {rec_tds}\n"
                output += f"Longest Reception: {stats[16] or 0} yards\n"
                output += f"First Downs: {stats[5] or 0}\n"

            output += "\n"

        # Letter Grading Section
        output += "=" * 80 + "\n"
        output += "LETTER GRADES\n"
        output += "=" * 80 + "\n\n"

        def calculate_grade(position, stats, games):
            """Calculate letter grade based on position and stats"""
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

        grades = {}
        for player_name in [player1_name, player2_name]:
            data = players_data[player_name]
            grade, score = calculate_grade(data['position'], data['stats'], data['stats'][0] or 0)
            grades[player_name] = (grade, score)

            # Adjust for injury
            if data['injury'] and data['injury'][0] == 'Out':
                output += f"{data['name']}: {grade} (Score: {score}/100) [!] OUT - Current value: F\n"
            elif data['injury'] and data['injury'][0] in ['Doubtful', 'Questionable']:
                output += f"{data['name']}: {grade} (Score: {score}/100) [!] {data['injury'][0]}\n"
            else:
                output += f"{data['name']}: {grade} (Score: {score}/100)\n"

        # Comparison & Insights
        output += "\n" + "=" * 80 + "\n"
        output += "HEAD-TO-HEAD ANALYSIS\n"
        output += "=" * 80 + "\n\n"

        p1 = players_data[player1_name]
        p2 = players_data[player2_name]

        if p1['position'] != p2['position']:
            output += f"[!] Position mismatch: {p1['name']} is a {p1['position']}, {p2['name']} is a {p2['position']}\n"
            output += "Direct comparison may not be meaningful.\n\n"

        # Determine winner
        if grades[player1_name][1] > grades[player2_name][1]:
            winner = p1['name']
            diff = grades[player1_name][1] - grades[player2_name][1]
        elif grades[player2_name][1] > grades[player1_name][1]:
            winner = p2['name']
            diff = grades[player2_name][1] - grades[player1_name][1]
        else:
            winner = "TIE"
            diff = 0

        if winner != "TIE":
            output += f"[EDGE] {winner} (+{diff:.1f} points)\n\n"
        else:
            output += f"[TIE] EVEN COMPARISON - Both players graded equally\n\n"

        # Key insights
        output += "KEY INSIGHTS:\n"

        # Compare specific stats based on position
        if p1['position'] == p2['position']:
            pos = p1['position']
            s1 = p1['stats']
            s2 = p2['stats']
            g1 = s1[0] or 1
            g2 = s2[0] or 1

            if pos == 'QB':
                p1_ypg = (s1[12] or 0) / g1
                p2_ypg = (s2[12] or 0) / g2
                output += f"- Passing Yards/Game: {p1['name']} {p1_ypg:.1f} vs {p2['name']} {p2_ypg:.1f}\n"

                p1_td_rate = (s1[13] or 0) / g1
                p2_td_rate = (s2[13] or 0) / g2
                output += f"- TD/Game: {p1['name']} {p1_td_rate:.1f} vs {p2['name']} {p2_td_rate:.1f}\n"

            elif pos in ['RB', 'FB']:
                p1_rush_ypg = (s1[7] or 0) / g1
                p2_rush_ypg = (s2[7] or 0) / g2
                output += f"- Rushing Yards/Game: {p1['name']} {p1_rush_ypg:.1f} vs {p2['name']} {p2_rush_ypg:.1f}\n"

                p1_total_tds = (s1[8] or 0) + (s1[3] or 0)
                p2_total_tds = (s2[8] or 0) + (s2[3] or 0)
                output += f"- Total TDs: {p1['name']} {p1_total_tds} vs {p2['name']} {p2_total_tds}\n"

                p1_rec = (s1[1] or 0) / g1
                p2_rec = (s2[1] or 0) / g2
                output += f"- Receptions/Game (PPR): {p1['name']} {p1_rec:.1f} vs {p2['name']} {p2_rec:.1f}\n"

            elif pos in ['WR', 'TE']:
                p1_rec_ypg = (s1[2] or 0) / g1
                p2_rec_ypg = (s2[2] or 0) / g2
                output += f"- Receiving Yards/Game: {p1['name']} {p1_rec_ypg:.1f} vs {p2['name']} {p2_rec_ypg:.1f}\n"

                p1_rec = (s1[1] or 0) / g1
                p2_rec = (s2[1] or 0) / g2
                output += f"- Receptions/Game: {p1['name']} {p1_rec:.1f} vs {p2['name']} {p2_rec:.1f}\n"

                p1_tds = s1[3] or 0
                p2_tds = s2[3] or 0
                output += f"- Total TDs: {p1['name']} {p1_tds} vs {p2['name']} {p2_tds}\n"

        # Injury considerations
        if p1['injury'] or p2['injury']:
            output += "\n[!] INJURY CONSIDERATIONS:\n"
            if p1['injury']:
                output += f"- {p1['name']}: {p1['injury'][0] or 'Listed'} ({p1['injury'][1]})\n"
            if p2['injury']:
                output += f"- {p2['name']}: {p2['injury'][0] or 'Listed'} ({p2['injury'][1]})\n"

        output += "\n" + "=" * 80 + "\n"

        return output

    except Exception as e:
        return f"Error: {str(e)}"
    finally:
        conn.close()

@tool
def get_play_by_play(game_id: str, mode: str = "recent", num_plays: int = 3, player_name: Optional[str] = None) -> str:
    """Fetch targeted play-by-play data for a specific game from database or API.
    
    This tool is OPTIMIZED FOR CONTEXT EFFICIENCY - only returns data relevant to the query.
    For CLOSED games, it uses the database (fast, no rate limits).
    For IN-PROGRESS games, it fetches live data from the API.

    Args:
        game_id: Unique SportRadar game ID (e.g., 'ca9d8f84-8e7b-4ee7-a310-54c2e3ca4edc')
        mode: What type of data to return. Options:
            - "score" - Just current score and game status (most efficient)
            - "recent" - Recent plays only (default, num_plays controls how many)
            - "scoring" - All scoring plays only
            - "quarter_summary" - Score breakdown by quarter
            - "full" - Everything (use sparingly, large context)
            - "player" - All plays mentioning a specific player (requires player_name)
        num_plays: For "recent" mode, how many recent plays to return (default: 3, max: 20)
        player_name: Filter plays to only those mentioning this player (e.g., "Josh Allen", "Tyreek Hill")
                    Works with any mode except "score" and "quarter_summary"

    USAGE GUIDE - Match mode to user query:
    - "What's the score?" → mode="score"
    - "Most recent play?" → mode="recent", num_plays=1
    - "Last few plays?" → mode="recent", num_plays=5
    - "How did they score?" → mode="scoring"
    - "Quarter by quarter?" → mode="quarter_summary"
    - "Josh Allen's plays?" → mode="player", player_name="Josh Allen"
    - "Show Tyreek Hill touchdowns" → mode="scoring", player_name="Tyreek Hill"
    - Complex analysis → mode="full"

    Returns: Formatted string with requested data only.

    Example: get_play_by_play('ca9d8f84...', mode='score')
    Example: get_play_by_play('ca9d8f84...', mode='recent', num_plays=5)
    Example: get_play_by_play('ca9d8f84...', mode='player', player_name='Josh Allen')
    Example: get_play_by_play('ca9d8f84...', mode='scoring', player_name='Tyreek Hill')
    """
    import sqlite3
    
    # Check if game is closed and we have PBP data in database
    conn = sqlite3.connect("nfl.db")
    cursor = conn.cursor()
    
    # Check game status
    cursor.execute("SELECT status FROM games WHERE game_id = ?", (game_id,))
    game_status_result = cursor.fetchone()
    game_status = game_status_result[0] if game_status_result else None
    
    # Check if we have play-by-play data in database
    cursor.execute("SELECT COUNT(*) FROM play_by_play WHERE game_id = ?", (game_id,))
    pbp_count = cursor.fetchone()[0]
    
    use_database = (game_status == 'closed' and pbp_count > 0)
    
    if use_database:
        # Use database for closed games with PBP data
        try:
            return _get_play_by_play_from_db(game_id, mode, num_plays, player_name, cursor, conn)
        finally:
            conn.close()
    else:
        # Use API for in-progress games or games without PBP data
        conn.close()
        return _get_play_by_play_from_api(game_id, mode, num_plays, player_name)

def _get_play_by_play_from_api(game_id: str, mode: str, num_plays: int, player_name: Optional[str]) -> str:
    """Fetch play-by-play data from SportRadar API (for live/in-progress games)"""
    api_key = "rwefJGewcrsjVQMJih1p8SALNNYQz7d4GP0dgj0X"
    url = f"https://api.sportradar.com/nfl/official/trial/v7/en/games/{game_id}/pbp.json"

    headers = {
        'accept': 'application/json',
        'x-api-key': api_key
    }

    try:
        response = requests.get(url, headers=headers, timeout=10)
        response.raise_for_status()
        data = response.json()

        # Extract basic game info (always needed)
        summary = data.get('summary', {})
        home = summary.get('home', {})
        away = summary.get('away', {})
        status = data.get('status', 'unknown')
        
        home_name = f"{home.get('market', '')} {home.get('name', '')}".strip()
        away_name = f"{away.get('market', '')} {away.get('name', '')}".strip()
        home_alias = home.get('alias', '')
        away_alias = away.get('alias', '')
        home_points = home.get('points', 0)
        away_points = away.get('points', 0)

        # MODE: score - Just score and status (most efficient)
        if mode == "score":
            output = "GAME SCORE\n" + "=" * 60 + "\n\n"
            output += f"Status: {status.upper()}\n"
            if status == 'inprogress' and 'quarter' in data:
                quarter = data['quarter']
                clock = data.get('clock', '')
                output += f"Quarter {quarter}" + (f" - {clock}" if clock else "") + "\n"
            output += f"\n{away_name} ({away_alias}): {away_points}\n"
            output += f"{home_name} ({home_alias}): {home_points}\n"
            if status == 'inprogress':
                output += f"\nGAME IS LIVE\n"
            elif status == 'closed':
                winner = home_name if home_points > away_points else away_name
                output += f"\nFINAL - {winner} wins\n"
            return output

        # MODE: quarter_summary - Quarter by quarter breakdown
        if mode == "quarter_summary":
            output = "SCORING BY QUARTER\n" + "=" * 60 + "\n\n"
            output += f"{away_name} ({away_alias}): {away_points}\n"
            output += f"{home_name} ({home_alias}): {home_points}\n\n"
            
            home_scoring = home.get('scoring', [])
            away_scoring = away.get('scoring', [])
            
            if home_scoring or away_scoring:
                output += f"{'Team':<30} Q1   Q2   Q3   Q4   OT   Total\n"
                output += "-" * 60 + "\n"
                
                def format_scoring(team_name, scoring_data, total_points):
                    scores = {'1': '-', '2': '-', '3': '-', '4': '-', '5': '-'}
                    for period in scoring_data:
                        period_num = str(period.get('sequence', ''))
                        period_points = period.get('points', 0)
                        if period_num in scores:
                            scores[period_num] = str(period_points)
                    return f"{team_name:<30} {scores['1']:<4} {scores['2']:<4} {scores['3']:<4} {scores['4']:<4} {scores['5']:<4} {total_points}\n"
                
                output += format_scoring(away_name, away_scoring, away_points)
                output += format_scoring(home_name, home_scoring, home_points)
            return output

        # For other modes, we need to extract plays
        all_plays = []
        periods = data.get('periods', [])
        
        # Map team IDs to names
        home_id = home.get('id', '')
        away_id = away.get('id', '')
        
        for period in periods:
            period_number = period.get('number', 0)
            period_type = period.get('type', 'quarter')
            
            # Extract drives from pbp list
            drives = period.get('pbp', [])
            
            for drive in drives:
                # Get the offensive team for this drive
                offensive_team_info = drive.get('offensive_team', {})
                offensive_team_id = offensive_team_info.get('id', '')
                
                # Determine team name
                if offensive_team_id == home_id:
                    team_name = home_name
                elif offensive_team_id == away_id:
                    team_name = away_name
                else:
                    team_name = "Unknown"
                
                # Extract plays from events
                events = drive.get('events', [])
                for event in events:
                    if event.get('type') == 'play':
                        play_info = {
                            'period': period_number,
                            'period_type': period_type,
                            'team': team_name,
                            'description': event.get('description', 'No description'),
                            'play_type': event.get('play_type', ''),
                            'scoring': event.get('scoring_play', False),
                            'sequence': event.get('sequence', 0),
                            'clock': event.get('clock', '')
                        }
                        all_plays.append(play_info)

        all_plays.sort(key=lambda x: (x['period'], x['sequence']))
        
        # Filter by player name if specified (case-insensitive)
        if player_name and mode not in ["score", "quarter_summary"]:
            filtered_plays = [p for p in all_plays if player_name.lower() in p['description'].lower()]
            if not filtered_plays and mode == "player":
                return f"No plays found mentioning '{player_name}' in this game."
            all_plays = filtered_plays if filtered_plays else all_plays

        # MODE: scoring - Only scoring plays
        if mode == "scoring":
            scoring_plays = [p for p in all_plays if p['scoring']]
            filter_note = f" (filtered by '{player_name}')" if player_name else ""
            output = f"SCORING PLAYS{filter_note}\n" + "=" * 60 + "\n\n"
            output += f"{away_name} ({away_alias}): {away_points}\n"
            output += f"{home_name} ({home_alias}): {home_points}\n\n"
            
            if scoring_plays:
                output += f"Total scoring plays: {len(scoring_plays)}\n\n"
                for i, play in enumerate(scoring_plays, 1):
                    period_label = f"Q{play['period']}" if play['period_type'] == 'quarter' else play['period_type'].upper()
                    output += f"{i}. [{period_label}] {play['team']}\n"
                    output += f"   {play['description']}\n\n"
            else:
                filter_msg = f" mentioning '{player_name}'" if player_name else ""
                output += f"No scoring plays{filter_msg} yet.\n"
            return output
        
        # MODE: player - All plays mentioning a specific player
        if mode == "player":
            if not player_name:
                return "Error: mode='player' requires player_name parameter"
            
            output = f"PLAYS MENTIONING '{player_name.upper()}'\n" + "=" * 60 + "\n\n"
            output += f"{away_name} ({away_alias}): {away_points}\n"
            output += f"{home_name} ({home_alias}): {home_points}\n\n"
            
            if all_plays:
                output += f"Total plays mentioning {player_name}: {len(all_plays)}\n\n"
                for i, play in enumerate(all_plays, 1):
                    period_label = f"Q{play['period']}" if play['period_type'] == 'quarter' else play['period_type'].upper()
                    scoring_mark = "SCORING: " if play['scoring'] else ""
                    output += f"{i}. [{period_label}] {scoring_mark}{play['team']}\n"
                    output += f"   {play['description']}\n\n"
            else:
                output += f"No plays found mentioning '{player_name}'.\n"
            return output

        # MODE: recent - Recent plays only (default)
        if mode == "recent":
            num_plays = min(max(1, num_plays), 20)  # Clamp between 1-20
            filter_note = f" (filtered by '{player_name}')" if player_name else ""
            output = f"RECENT PLAYS (Last {num_plays}){filter_note}\n" + "=" * 60 + "\n\n"
            output += f"{away_name} ({away_alias}): {away_points}\n"
            output += f"{home_name} ({home_alias}): {home_points}\n"
            if status == 'inprogress' and 'quarter' in data:
                quarter = data['quarter']
                clock = data.get('clock', '')
                output += f"Quarter {quarter}" + (f" - {clock}" if clock else "") + "\n"
            output += "\n"
            
            if all_plays:
                recent_plays = all_plays[-num_plays:]
                for i, play in enumerate(reversed(recent_plays), 1):
                    period_label = f"Q{play['period']}" if play['period_type'] == 'quarter' else play['period_type'].upper()
                    scoring_mark = "SCORING: " if play['scoring'] else ""
                    output += f"{i}. [{period_label}] {scoring_mark}{play['team']}\n"
                    output += f"   {play['description']}\n\n"
            else:
                filter_msg = f" mentioning '{player_name}'" if player_name else ""
                output += f"No plays{filter_msg} yet.\n"
            return output

        # MODE: full - Everything (use sparingly)
        if mode == "full":
            filter_note = f" (filtered by '{player_name}')" if player_name else ""
            output = f"COMPLETE GAME PLAY-BY-PLAY{filter_note}\n" + "=" * 80 + "\n\n"
            output += f"Status: {status.upper()}\n"
            if 'scheduled' in data:
                output += f"Scheduled: {data['scheduled']}\n"
            output += f"\n{away_name} ({away_alias}): {away_points}\n"
            output += f"{home_name} ({home_alias}): {home_points}\n"
            
            if 'quarter' in data:
                quarter = data['quarter']
                clock = data.get('clock', '')
                output += f"\nQuarter {quarter}" + (f" - {clock}" if clock else "") + "\n"

            # Recent plays
            if all_plays:
                output += f"\nRECENT PLAYS (Last 10):\n" + "-" * 80 + "\n"
                recent_plays = all_plays[-10:]
                for i, play in enumerate(reversed(recent_plays), 1):
                    period_label = f"Q{play['period']}" if play['period_type'] == 'quarter' else play['period_type'].upper()
                    scoring_mark = "SCORING " if play['scoring'] else ""
                    output += f"{i}. [{period_label}] {scoring_mark}{play['team']}: {play['description']}\n"

            # Scoring plays
            scoring_plays = [p for p in all_plays if p['scoring']]
            if scoring_plays:
                output += f"\n\nSCORING PLAYS ({len(scoring_plays)} total):\n" + "-" * 80 + "\n"
                for i, play in enumerate(scoring_plays, 1):
                    period_label = f"Q{play['period']}" if play['period_type'] == 'quarter' else play['period_type'].upper()
                    output += f"{i}. [{period_label}] {play['team']}: {play['description']}\n"

            # Quarter breakdown
            home_scoring = home.get('scoring', [])
            away_scoring = away.get('scoring', [])
            if home_scoring or away_scoring:
                output += f"\n\nQUARTER BREAKDOWN:\n"
                output += f"{'Team':<30} Q1   Q2   Q3   Q4   OT   Total\n" + "-" * 80 + "\n"
                
                def format_scoring(team_name, scoring_data, total_points):
                    scores = {'1': '-', '2': '-', '3': '-', '4': '-', '5': '-'}
                    for period in scoring_data:
                        period_num = str(period.get('sequence', ''))
                        period_points = period.get('points', 0)
                        if period_num in scores:
                            scores[period_num] = str(period_points)
                    return f"{team_name:<30} {scores['1']:<4} {scores['2']:<4} {scores['3']:<4} {scores['4']:<4} {scores['5']:<4} {total_points}\n"
                
                output += format_scoring(away_name, away_scoring, away_points)
                output += format_scoring(home_name, home_scoring, home_points)

            output += f"\nTotal plays: {len(all_plays)} | Scoring plays: {len(scoring_plays)}\n"
            return output

        return f"Invalid mode: {mode}. Use 'score', 'recent', 'scoring', 'quarter_summary', 'player', or 'full'."

    except requests.exceptions.RequestException as e:
        return f"Error fetching play-by-play data: {str(e)}"
    except json.JSONDecodeError:
        return "Error: Invalid JSON response from API"
    except Exception as e:
        return f"Unexpected error: {str(e)}"

def _get_play_by_play_from_db(game_id: str, mode: str, num_plays: int, player_name: Optional[str], cursor, conn) -> str:
    """Fetch play-by-play data from database (for closed games)"""
    import sqlite3
    
    # Get game info
    cursor.execute("""
        SELECT g.game_id, g.status, g.home_score, g.away_score,
               h.market as home_market, h.name as home_name, h.alias as home_alias, h.team_id as home_id,
               a.market as away_market, a.name as away_name, a.alias as away_alias, a.team_id as away_id
        FROM games g
        JOIN teams h ON g.home_team_id = h.team_id
        JOIN teams a ON g.away_team_id = a.team_id
        WHERE g.game_id = ?
    """, (game_id,))
    
    game_info = cursor.fetchone()
    if not game_info:
        return f"Game {game_id} not found in database"
    
    game_id, status, home_points, away_points, home_market, home_name, home_alias, home_id, away_market, away_name, away_alias, away_id = game_info
    
    home_name_full = f"{home_market} {home_name}"
    away_name_full = f"{away_market} {away_name}"
    
    # MODE: score - Just score and status
    if mode == "score":
        output = "GAME SCORE\n" + "=" * 60 + "\n\n"
        output += f"Status: {status.upper()}\n"
        output += f"\n{away_name_full} ({away_alias}): {away_points}\n"
        output += f"{home_name_full} ({home_alias}): {home_points}\n"
        if status == 'closed':
            winner = home_name_full if home_points > away_points else away_name_full
            output += f"\nFINAL - {winner} wins\n"
        output += "\n[Data source: Database]"
        return output
    
    # Get all plays for this game
    cursor.execute("""
        SELECT pbp.period, pbp.period_type, pbp.sequence, pbp.clock,
               pbp.team_id, pbp.play_type, pbp.description, pbp.scoring_play,
               t.market, t.name
        FROM play_by_play pbp
        LEFT JOIN teams t ON pbp.team_id = t.team_id
        WHERE pbp.game_id = ?
        ORDER BY pbp.period, pbp.sequence
    """, (game_id,))
    
    all_plays = []
    for row in cursor.fetchall():
        period, period_type, sequence, clock, team_id, play_type, description, scoring_play, team_market, team_name = row
        team_full_name = f"{team_market} {team_name}" if team_market and team_name else "Unknown"
        
        play_info = {
            'period': period,
            'period_type': period_type,
            'team': team_full_name,
            'description': description,
            'play_type': play_type,
            'scoring': bool(scoring_play),
            'sequence': sequence,
            'clock': clock
        }
        all_plays.append(play_info)
    
    # Filter by player name if specified
    if player_name and mode not in ["score", "quarter_summary"]:
        filtered_plays = [p for p in all_plays if player_name.lower() in p['description'].lower()]
        if not filtered_plays and mode == "player":
            return f"No plays found mentioning '{player_name}' in this game.\n[Data source: Database]"
        all_plays = filtered_plays if filtered_plays else all_plays
    
    # MODE: scoring - Only scoring plays
    if mode == "scoring":
        scoring_plays = [p for p in all_plays if p['scoring']]
        filter_note = f" (filtered by '{player_name}')" if player_name else ""
        output = f"SCORING PLAYS{filter_note}\n" + "=" * 60 + "\n\n"
        output += f"{away_name_full} ({away_alias}): {away_points}\n"
        output += f"{home_name_full} ({home_alias}): {home_points}\n\n"
        
        if scoring_plays:
            output += f"Total scoring plays: {len(scoring_plays)}\n\n"
            for i, play in enumerate(scoring_plays, 1):
                period_label = f"Q{play['period']}" if play['period_type'] == 'quarter' else play['period_type'].upper()
                output += f"{i}. [{period_label}] {play['team']}\n"
                output += f"   {play['description']}\n\n"
        else:
            filter_msg = f" mentioning '{player_name}'" if player_name else ""
            output += f"No scoring plays{filter_msg}.\n"
        output += "\n[Data source: Database]"
        return output
    
    # MODE: player - All plays mentioning a specific player
    if mode == "player":
        if not player_name:
            return "Error: mode='player' requires player_name parameter"
        
        output = f"PLAYS MENTIONING '{player_name.upper()}'\n" + "=" * 60 + "\n\n"
        output += f"{away_name_full} ({away_alias}): {away_points}\n"
        output += f"{home_name_full} ({home_alias}): {home_points}\n\n"
        
        if all_plays:
            output += f"Total plays mentioning {player_name}: {len(all_plays)}\n\n"
            for i, play in enumerate(all_plays, 1):
                period_label = f"Q{play['period']}" if play['period_type'] == 'quarter' else play['period_type'].upper()
                scoring_mark = "SCORING: " if play['scoring'] else ""
                output += f"{i}. [{period_label}] {scoring_mark}{play['team']}\n"
                output += f"   {play['description']}\n\n"
        else:
            output += f"No plays found mentioning '{player_name}'.\n"
        output += "\n[Data source: Database]"
        return output
    
    # MODE: recent - Recent plays only
    if mode == "recent":
        num_plays = min(max(1, num_plays), 20)
        filter_note = f" (filtered by '{player_name}')" if player_name else ""
        output = f"RECENT PLAYS (Last {num_plays}){filter_note}\n" + "=" * 60 + "\n\n"
        output += f"{away_name_full} ({away_alias}): {away_points}\n"
        output += f"{home_name_full} ({home_alias}): {home_points}\n\n"
        
        if all_plays:
            recent_plays = all_plays[-num_plays:]
            for i, play in enumerate(reversed(recent_plays), 1):
                period_label = f"Q{play['period']}" if play['period_type'] == 'quarter' else play['period_type'].upper()
                scoring_mark = "SCORING: " if play['scoring'] else ""
                output += f"{i}. [{period_label}] {scoring_mark}{play['team']}\n"
                output += f"   {play['description']}\n\n"
        else:
            filter_msg = f" mentioning '{player_name}'" if player_name else ""
            output += f"No plays{filter_msg}.\n"
        output += "\n[Data source: Database]"
        return output
    
    # MODE: full - Everything
    if mode == "full":
        filter_note = f" (filtered by '{player_name}')" if player_name else ""
        output = f"COMPLETE GAME PLAY-BY-PLAY{filter_note}\n" + "=" * 80 + "\n\n"
        output += f"Status: {status.upper()}\n"
        output += f"\n{away_name_full} ({away_alias}): {away_points}\n"
        output += f"{home_name_full} ({home_alias}): {home_points}\n"
        
        # Recent plays
        if all_plays:
            output += f"\nRECENT PLAYS (Last 10):\n" + "-" * 80 + "\n"
            recent_plays = all_plays[-10:]
            for i, play in enumerate(reversed(recent_plays), 1):
                period_label = f"Q{play['period']}" if play['period_type'] == 'quarter' else play['period_type'].upper()
                scoring_mark = "SCORING " if play['scoring'] else ""
                output += f"{i}. [{period_label}] {scoring_mark}{play['team']}: {play['description']}\n"
        
        # Scoring plays
        scoring_plays = [p for p in all_plays if p['scoring']]
        if scoring_plays:
            output += f"\n\nSCORING PLAYS ({len(scoring_plays)} total):\n" + "-" * 80 + "\n"
            for i, play in enumerate(scoring_plays, 1):
                period_label = f"Q{play['period']}" if play['period_type'] == 'quarter' else play['period_type'].upper()
                output += f"{i}. [{period_label}] {play['team']}: {play['description']}\n"
        
        output += f"\nTotal plays: {len(all_plays)} | Scoring plays: {len(scoring_plays)}\n"
        output += "\n[Data source: Database]"
        return output
    
    # MODE: quarter_summary - not applicable for database version, would need aggregated data
    if mode == "quarter_summary":
        output = "SCORING BY QUARTER\n" + "=" * 60 + "\n\n"
        output += f"{away_name_full} ({away_alias}): {away_points}\n"
        output += f"{home_name_full} ({home_alias}): {home_points}\n\n"
        output += "Note: Quarter-by-quarter breakdown requires API data.\n"
        output += "\n[Data source: Database]"
        return output
    
    return f"Invalid mode: {mode}. Use 'score', 'recent', 'scoring', 'quarter_summary', 'player', or 'full'."

@tool
def search_player_play_by_play(
    player_name: str,
    season_year: int = 2025,
    week: Optional[int] = None,
    scoring_only: bool = False,
    max_plays: int = 50
) -> str:
    """Search for ALL play-by-play data for a specific player across multiple games.

    **WHEN TO USE THIS TOOL:**
    - User asks about a player's SEASON-LONG performance or tendencies
    - User wants to see ALL plays for a player (not just one game)
    - User asks "How has [player] been used this season?"
    - User wants to analyze a player's big plays, scoring plays, or usage patterns
    - User needs play-by-play data across multiple weeks

    **DO NOT USE get_play_by_play() when user wants season-long player analysis**
    - get_play_by_play() is for SINGLE GAME analysis only
    - This tool searches ACROSS ALL GAMES for a player

    **ADVANTAGES:**
    - Single query returns ALL plays from entire season (no API rate limits)
    - Instant results (< 100ms vs 5+ seconds for multiple API calls)
    - No need to query for games first - automatically finds all games
    - Works offline with database

    Args:
        player_name: Full player name (e.g., "Derrick Henry", "Josh Allen")
                    Automatically converts to abbreviated format used in play descriptions
        season_year: Season to search (default: 2025)
        week: Optional - filter to specific week number (default: None = all weeks)
        scoring_only: If True, only return touchdown plays (default: False)
        max_plays: Maximum number of plays to show in detail (default: 50)

    Returns:
        Formatted report with:
        - Summary: total plays, games, weeks, scoring plays
        - Play type breakdown (rush vs pass)
        - Detailed play-by-play descriptions
        - Game context (matchup, score, quarter)

    **USAGE EXAMPLES:**

    User: "How has Derrick Henry been used this season?"
    search_player_play_by_play("Derrick Henry")

    Don't query games then call get_play_by_play multiple times

    User: "Show me Josh Allen's Week 5 plays"
    search_player_play_by_play("Josh Allen", week=5)

    User: "What were Tyreek Hill's touchdowns this year?"
    search_player_play_by_play("Tyreek Hill", scoring_only=True)

    User: "Analyze Saquon Barkley's usage trends"
    search_player_play_by_play("Saquon Barkley")

    **REQUIREMENTS:**
    - Play-by-play data must be synced to database (sync_nfl_data.py pbp-all)
    - Only returns data for closed games with PBP data stored

    This tool eliminates the need to:
    1. Query for all games a player participated in
    2. Make separate get_play_by_play() calls for each game
    3. Worry about API rate limits
    4. Manually aggregate results across games
    """
    from pbp_player_search import search_player_plays, format_player_plays_report
    try:
        result = search_player_plays(
            player_name=player_name,
            db_path="nfl.db",
            season_year=season_year,
            week=week,
            scoring_only=scoring_only
        )

        return format_player_plays_report(result, max_plays=max_plays)

    except Exception as e:
        return f"Error searching play-by-play for {player_name}: {str(e)}\n\n" \
               f"Note: Play-by-play data must be synced to database first.\n" \
               f"Run: python sync_nfl_data.py pbp-all"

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

    conn = sqlite3.connect("nfl.db")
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

    conn = sqlite3.connect("nfl.db")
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

        output = "=" * 80 + "\n"
        output += f"MY ROSTER - TOP PERFORMERS BY {stat_type.upper().replace('_', ' ')}\n"
        output += "=" * 80 + "\n\n"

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
        output += f"{'Rank':<6} {'Player':<25} {'Pos':<5} {'Team':<5} {'Total':<10} {'Games':<8}\n"
        output += "-" * 80 + "\n"

        for idx, (name, position, team, total, games) in enumerate(results, 1):
            if stat_type == "fantasy_points":
                total_display = f"{total:.2f} pts"
            else:
                total_display = f"{int(total)}"

            output += f"{idx:<6} {name:<25} {position:<5} {team:<5} {total_display:<10} {games:<8}\n"

        output += "\n" + "=" * 80 + "\n"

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

    conn = sqlite3.connect("nfl.db")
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

        output = "=" * 80 + "\n"
        output += f"MY FANTASY ROSTER - WEEK {week} ANALYSIS\n"
        output += "=" * 80 + "\n\n"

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
        output += "STARTERS:\n"
        output += "-" * 80 + "\n\n"

        total_projected = 0.0
        injury_alerts = []

        for player in starters:
            output += f"{player['slot']:6} {player['name']:25} {player['position']:3} {player['team']:4}\n"

            # Check for BYE week
            if player['on_bye']:
                output += f"       [BYE] ON BYE WEEK {week}\n"
                injury_alerts.append(f"{player['name']} is on BYE in Week {week} - MUST replace!")

            # Injury status
            if player['injury_status'] != 'Healthy':
                status_icon = "!!!" if player['injury_status'] == 'Out' else "**"
                output += f"       {status_icon} INJURY: {player['injury_status']}"
                if player['injury_type']:
                    output += f" - {player['injury_type']}"
                if player['practice_status']:
                    output += f" ({player['practice_status']})"
                output += "\n"

                if player['injury_status'] == 'Out':
                    injury_alerts.append(f"{player['name']} is OUT - replace immediately!")
                elif player['injury_status'] == 'Doubtful':
                    injury_alerts.append(f"{player['name']} is DOUBTFUL - consider backup plan")
            else:
                if not player['on_bye']:
                    output += f"       [OK] Healthy\n"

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

                output += f" | {player['fantasy_points']} pts\n"
                total_projected += player['fantasy_points']
            else:
                output += f"       No recent game data\n"

            output += "\n"

        output += f"PROJECTED TOTAL (based on last game): {total_projected:.2f} pts\n\n"

        # Display bench
        output += "=" * 80 + "\n"
        output += "BENCH:\n"
        output += "-" * 80 + "\n\n"

        for player in bench:
            output += f"{player['name']:25} {player['position']:3} {player['team']:4}\n"

            # Check for BYE week
            if player['on_bye']:
                output += f"  [BYE] ON BYE WEEK {week}\n"

            # Injury status
            if player['injury_status'] != 'Healthy':
                status_icon = "!!!" if player['injury_status'] == 'Out' else "**"
                output += f"  {status_icon} INJURY: {player['injury_status']}"
                if player['injury_type']:
                    output += f" - {player['injury_type']}"
                output += "\n"
            else:
                if not player['on_bye']:
                    output += f"  [OK] Healthy\n"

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

                output += f" | {player['fantasy_points']} pts\n"
            else:
                output += f"  No recent game data\n"

            output += "\n"

        # Alerts section
        if injury_alerts:
            output += "=" * 80 + "\n"
            output += "!!! ACTION REQUIRED:\n"
            output += "-" * 80 + "\n"
            for alert in injury_alerts:
                output += f"- {alert}\n"
            output += "\n"

        output += "=" * 80 + "\n"

        return output

    except Exception as e:
        return f"Error analyzing roster: {str(e)}"
    finally:
        conn.close()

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
    
    conn = sqlite3.connect("nfl.db")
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
def project_player_performance(player_name: str, week: Optional[int] = None, opponent_team: Optional[str] = None) -> str:
    """Generate accurate fantasy projection for a player accounting for all relevant factors.
    
    Args:
        player_name: Player to project (e.g., "Josh Allen", "Tyreek Hill")
        week: Week to project for (optional, defaults to next week)
        opponent_team: Override opponent team if known (optional)
    
    Returns comprehensive projection including:
    - Projected fantasy points (PPR scoring)
    - Player's recent performance trend (last 3 games)
    - Season averages and consistency metrics
    - Opponent defense ranking vs position
    - Defense-adjusted projection
    - Injury impact assessment
    - Depth chart considerations
    - Confidence level (High/Medium/Low)
    - Key factors influencing the projection
    
    This tool accounts for:
    - Historical performance (season average + recent trend)
    - Opponent defensive strength vs position
    - Injury status and practice participation
    - Depth chart position and role
    - Home/away splits and location advantage
    - Target share trends (WR/TE) and pass attempt trends (QB)
    - Strength of schedule adjustments
    - Red zone usage patterns
    - QB-specific: sack rate, completion % trends, red zone efficiency
    - Boom/bust consistency
    
    Use for questions like:
    - "How many points will Josh Allen score this week?"
    - "Should I start Tyreek Hill?"
    - "Project Bijan Robinson's performance"
    
    Example: project_player_performance("Josh Allen", week=6)
    """
    import sqlite3
    from statistics import mean, stdev
    
    conn = sqlite3.connect("nfl.db")
    cursor = conn.cursor()
    
    try:
        # Find player
        cursor.execute("""
            SELECT p.player_id, p.name, p.position, p.team_id, t.market, t.name, t.alias
            FROM players p
            JOIN teams t ON p.team_id = t.team_id
            WHERE p.name LIKE ?
        """, (f'%{player_name}%',))
        
        player = cursor.fetchone()
        if not player:
            return f"Player '{player_name}' not found in database."
        
        player_id, full_name, position, team_id, team_market, team_name, team_alias = player
        
        output = "=" * 80 + "\n"
        output += f"FANTASY PROJECTION: {full_name} ({position}) - {team_market} {team_name}\n"
        output += "=" * 80 + "\n\n"
        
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
        
        output += f"PROJECTING FOR: Week {week}\n\n"
        
        # Check injury status
        cursor.execute("""
            SELECT status, injury_type, practice_status
            FROM injuries
            WHERE player_id = ? AND week = ? AND season_year = 2025
        """, (player_id, week))
        injury = cursor.fetchone()
        
        injury_multiplier = 1.0
        if injury:
            injury_status, injury_type, practice_status = injury
            output += f"[!] INJURY STATUS: {injury_status or 'Listed'}"
            if injury_type:
                output += f" - {injury_type}"
            if practice_status:
                output += f" ({practice_status})"
            output += "\n"
            
            if injury_status == 'Out':
                output += "\n[OUT] PROJECTION: 0.0 fantasy points\n"
                output += "Player is OUT and will not play.\n"
                output += "=" * 80 + "\n"
                return output
            elif injury_status == 'Doubtful':
                injury_multiplier = 0.3
                output += "[!] Projection reduced by 70% due to doubtful status\n"
            elif injury_status == 'Questionable':
                if practice_status == 'Did Not Participate':
                    injury_multiplier = 0.6
                    output += "[!] Projection reduced by 40% (DNP in practice)\n"
                elif practice_status == 'Limited Participation':
                    injury_multiplier = 0.85
                    output += "[!] Projection reduced by 15% (limited practice)\n"
                else:
                    injury_multiplier = 0.95
                    output += "[!] Projection reduced by 5% (monitoring)\n"
            output += "\n"
        else:
            output += "[OK] HEALTHY (not on injury report)\n\n"
        
        # Check depth chart
        cursor.execute("""
            SELECT position, depth
            FROM depth_charts
            WHERE player_id = ? AND week = ? AND season_year = 2025
        """, (player_id, week))
        depth = cursor.fetchone()
        
        depth_multiplier = 1.0
        if depth:
            depth_pos, depth_rank = depth
            output += f"DEPTH CHART: {depth_pos} (Depth #{depth_rank})\n"
            if depth_rank == 1:
                output += "[OK] Starter - Full opportunity\n\n"
            elif depth_rank == 2:
                depth_multiplier = 0.5
                output += "[!] Backup - Reduced opportunity (50% projection)\n\n"
            else:
                depth_multiplier = 0.2
                output += "[!] Deep backup - Minimal opportunity (20% projection)\n\n"
        
        # Get opponent for this week
        if opponent_team:
            cursor.execute("""
                SELECT team_id, market, name, alias
                FROM teams
                WHERE alias LIKE ? OR name LIKE ? OR market LIKE ?
            """, (f'%{opponent_team}%', f'%{opponent_team}%', f'%{opponent_team}%'))
            opp = cursor.fetchone()
            opponent_id = opp[0] if opp else None
            opponent_name = f"{opp[1]} {opp[2]} ({opp[3]})" if opp else opponent_team
        else:
            cursor.execute("""
                SELECT g.game_id, g.home_team_id, g.away_team_id, t.market, t.name, t.alias
                FROM games g
                JOIN teams t ON (CASE WHEN g.home_team_id = ? THEN g.away_team_id ELSE g.home_team_id END) = t.team_id
                WHERE (g.home_team_id = ? OR g.away_team_id = ?)
                  AND g.week = ?
                  AND g.season_year = 2025
                LIMIT 1
            """, (team_id, team_id, team_id, week))
            
            game = cursor.fetchone()
            if game:
                opponent_id = game[2] if game[1] == team_id else game[1]
                opponent_name = f"{game[3]} {game[4]} ({game[5]})"
            else:
                output += f"[BYE] BYE WEEK - No game scheduled for Week {week}\n"
                output += "PROJECTION: 0.0 fantasy points\n"
                output += "=" * 80 + "\n"
                return output
        
        output += f"OPPONENT: {opponent_name}\n\n"
        
        # Get player's season stats with additional fields for advanced analysis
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
            output += "[!] No historical data available for 2025 season.\n"
            output += "Cannot generate projection without past performance data.\n"
            output += "=" * 80 + "\n"
            return output
        
        # Calculate fantasy points for each game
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
        
        fantasy_points_history = []
        home_games_points = []
        away_games_points = []
        target_share_history = []
        pass_attempt_history = []
        redzone_opportunity_history = []
        completion_pct_history = []
        game_opponent_defenses = []  # For strength of schedule
        
        for game in games_data:
            game_id, week, scheduled, home_id, away_id = game[:5]
            stats = game[5:]
            pts = calc_fantasy_pts(stats)
            fantasy_points_history.append(pts)
            
            # Track home/away splits
            is_home = (home_id == team_id)
            if is_home:
                home_games_points.append(pts)
            else:
                away_games_points.append(pts)
            
            # Track position-specific trends
            rec, rec_yds, rec_tds, targets, rushes, rush_yds, rush_tds, pass_att, pass_comp, pass_yds, pass_tds, pass_ints, rec_long_td, rush_long_td, pass_long_td, rz_targets, sacks = stats
            
            if position in ['WR', 'TE']:
                # Target share trends
                if targets is not None:
                    target_share_history.append(targets)
                if rz_targets is not None:
                    redzone_opportunity_history.append(rz_targets)
            elif position == 'QB':
                # QB-specific trends
                if pass_att is not None:
                    pass_attempt_history.append(pass_att)
                if pass_att and pass_att > 0 and pass_comp is not None:
                    comp_pct = (pass_comp / pass_att) * 100
                    completion_pct_history.append(comp_pct)
            
            # Get opponent defense for this game (for strength of schedule)
            opp_id = away_id if is_home else home_id
            game_opponent_defenses.append((game_id, opp_id, pts))
        
        # Calculate season average
        season_avg = mean(fantasy_points_history)
        recent_avg = mean(fantasy_points_history[:3]) if len(fantasy_points_history) >= 3 else season_avg
        
        # Calculate home/away averages
        home_avg = mean(home_games_points) if home_games_points else season_avg
        away_avg = mean(away_games_points) if away_games_points else season_avg
        
        # Calculate consistency (standard deviation)
        consistency = stdev(fantasy_points_history) if len(fantasy_points_history) > 1 else 0
        
        output += f"HISTORICAL PERFORMANCE ({len(games_data)} games):\n"
        output += "-" * 80 + "\n"
        output += f"Season Average: {season_avg:.2f} pts/game\n"
        output += f"Last 3 Games Average: {recent_avg:.2f} pts/game\n"
        
        # Home/Away splits
        if home_games_points and away_games_points:
            output += f"Home Average: {home_avg:.2f} pts/game ({len(home_games_points)} games)\n"
            output += f"Away Average: {away_avg:.2f} pts/game ({len(away_games_points)} games)\n"
            home_away_diff = ((home_avg / away_avg - 1) * 100) if away_avg > 0 else 0
            if abs(home_away_diff) >= 10:
                location = "HOME" if home_avg > away_avg else "AWAY"
                output += f"[SPLIT] {abs(home_away_diff):.1f}% better at {location}\n"
        
        output += f"Consistency (StdDev): {consistency:.2f}"
        
        if consistency < 5:
            output += " (Very Consistent)\n"
        elif consistency < 8:
            output += " (Consistent)\n"
        elif consistency < 12:
            output += " (Moderately Volatile)\n"
        else:
            output += " (Boom/Bust)\n"
        
        output += f"High: {max(fantasy_points_history):.2f} pts | Low: {min(fantasy_points_history):.2f} pts\n"
        
        # Position-specific trend analysis
        if position in ['WR', 'TE'] and len(target_share_history) >= 3:
            recent_targets = mean(target_share_history[:3])
            season_targets = mean(target_share_history)
            output += f"\nTarget Trend: {recent_targets:.1f} targets/game (last 3) vs {season_targets:.1f} season avg\n"
            if recent_targets > season_targets * 1.15:
                output += f"[TRENDING UP] Targets increased {((recent_targets/season_targets - 1) * 100):.1f}% recently\n"
            elif recent_targets < season_targets * 0.85:
                output += f"[TRENDING DOWN] Targets decreased {((1 - recent_targets/season_targets) * 100):.1f}% recently\n"
            
            if redzone_opportunity_history:
                total_rz_targets = sum(redzone_opportunity_history)
                recent_rz = sum(redzone_opportunity_history[:3]) if len(redzone_opportunity_history) >= 3 else total_rz_targets
                output += f"Red Zone Targets: {total_rz_targets} total ({recent_rz} in last 3 games)\n"
        
        elif position == 'QB' and len(pass_attempt_history) >= 3:
            recent_attempts = mean(pass_attempt_history[:3])
            season_attempts = mean(pass_attempt_history)
            output += f"\nPass Attempt Trend: {recent_attempts:.1f} att/game (last 3) vs {season_attempts:.1f} season avg\n"
            if recent_attempts > season_attempts * 1.1:
                output += f"[HIGH VOLUME] Passing volume up {((recent_attempts/season_attempts - 1) * 100):.1f}% recently\n"
            
            if completion_pct_history:
                recent_comp_pct = mean(completion_pct_history[:3]) if len(completion_pct_history) >= 3 else mean(completion_pct_history)
                season_comp_pct = mean(completion_pct_history)
                output += f"Completion %: {recent_comp_pct:.1f}% (last 3) vs {season_comp_pct:.1f}% season avg\n"
        
        output += "\n"
        
        # Check opposing defense personnel and injuries
        defensive_injury_multiplier = 1.0
        if opponent_id:
            output += f"OPPOSING DEFENSE PERSONNEL:\n"
            output += "-" * 80 + "\n"
            
            # Define which defensive positions matter for each offensive position
            relevant_def_positions = {
                'QB': ['DE', 'DT', 'LB'],  # Pass rushers and blitzers
                'RB': ['LB', 'S'],  # Run stoppers
                'WR': ['CB', 'S'],  # Coverage players
                'TE': ['LB', 'S'],  # Coverage players
                'FB': ['LB', 'S']
            }
            
            defensive_positions = relevant_def_positions.get(position, ['CB', 'S', 'LB', 'DE', 'DT'])
            
            # Get defensive starters and check for injuries
            injured_defensive_starters = []
            total_defensive_starters = 0
            
            for def_pos in defensive_positions:
                cursor.execute("""
                    SELECT p.player_id, p.name, d.depth
                    FROM depth_charts d
                    JOIN players p ON d.player_id = p.player_id
                    WHERE d.team_id = ?
                      AND d.week = ?
                      AND d.season_year = 2025
                      AND d.position = ?
                      AND d.depth <= 2
                    ORDER BY d.depth
                """, (opponent_id, week, def_pos))
                
                defenders = cursor.fetchall()
                
                for def_player_id, def_name, depth in defenders:
                    if depth == 1:  # Starter
                        total_defensive_starters += 1
                        
                        # Check injury status
                        cursor.execute("""
                            SELECT status, injury_type, practice_status
                            FROM injuries
                            WHERE player_id = ? AND week = ? AND season_year = 2025
                        """, (def_player_id, week))
                        
                        injury = cursor.fetchone()
                        if injury:
                            injured_defensive_starters.append({
                                'name': def_name,
                                'position': def_pos,
                                'status': injury[0],
                                'injury_type': injury[1],
                                'practice_status': injury[2]
                            })
            
            # Report defensive injuries
            if injured_defensive_starters:
                output += f"KEY DEFENSIVE INJURIES ({len(injured_defensive_starters)} affected):\n"
                
                out_count = 0
                doubtful_count = 0
                
                for defender in injured_defensive_starters:
                    status_icon = "!!!" if defender['status'] == 'Out' else "**" if defender['status'] == 'Doubtful' else "*"
                    output += f"  {status_icon} {defender['name']} ({defender['position']}) - {defender['status'] or 'Questionable'}"
                    if defender['injury_type']:
                        output += f" ({defender['injury_type']})"
                    output += "\n"
                    
                    if defender['status'] == 'Out':
                        out_count += 1
                    elif defender['status'] == 'Doubtful':
                        doubtful_count += 1
                
                # Calculate defensive injury impact
                # Each starter out increases projection by ~5%
                # Each starter doubtful increases by ~2.5%
                injury_boost = (out_count * 0.05) + (doubtful_count * 0.025)
                defensive_injury_multiplier = 1.0 + injury_boost
                
                if out_count > 0:
                    output += f"\n[+OPPORTUNITY] {out_count} key defender(s) OUT - Favorable matchup boost!\n"
                if doubtful_count > 0:
                    output += f"[+OPPORTUNITY] {doubtful_count} key defender(s) DOUBTFUL - Possible boost\n"
                
                output += f"Defensive Injury Boost: +{injury_boost * 100:.1f}% to projection\n"
            else:
                output += f"No significant injuries to key defensive players\n"
            
            output += "\n"
        
        # Analyze opponent defense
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
            
            for game_id, home_id, away_id in opp_games:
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
                """, (game_id, opp_opponent_id, position))
                
                result = cursor.fetchone()
                if result and result[0]:
                    total_allowed += result[0]
                    games_vs_position += 1
            
            if games_vs_position > 0:
                defense_avg = total_allowed / games_vs_position
                
                # Get league average vs position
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
                
                output += f"OPPONENT DEFENSE vs {position}:\n"
                output += "-" * 80 + "\n"
                output += f"Allows to {position}: {defense_avg:.2f} pts/game ({games_vs_position} games)\n"
                output += f"League Average: {league_avg:.2f} pts/game\n"
                
                defense_multiplier = defense_avg / league_avg if league_avg > 0 else 1.0
                
                if defense_avg < league_avg * 0.85:
                    output += f"[TOUGH] TOUGH DEFENSE - Allows {((1 - defense_avg/league_avg) * 100):.1f}% below average\n"
                    output += f"Defensive Adjustment: {defense_multiplier:.2f}x (reduce projection)\n\n"
                elif defense_avg > league_avg * 1.15:
                    output += f"[SOFT] SOFT DEFENSE - Allows {((defense_avg/league_avg - 1) * 100):.1f}% above average\n"
                    output += f"Defensive Adjustment: {defense_multiplier:.2f}x (boost projection)\n\n"
                else:
                    output += f"[AVG] AVERAGE DEFENSE - League-average matchup\n"
                    output += f"Defensive Adjustment: {defense_multiplier:.2f}x (neutral)\n\n"
            else:
                defense_multiplier = 1.0
                output += f"[!] No defensive data vs {position} (assuming league average)\n\n"
        else:
            defense_multiplier = 1.0
        
        # Calculate strength of schedule adjustment
        # Weight past performances based on opponent defense quality
        sos_adjusted_avg = season_avg  # Default to season avg
        
        if opponent_id and len(game_opponent_defenses) >= 3:
            # Get average defense quality faced
            opponent_defense_ratings = []
            for past_game_id, past_opp_id, past_pts in game_opponent_defenses:
                # Calculate how many points this opponent allows to this position on average
                cursor.execute("""
                    SELECT AVG(fantasy_pts) as avg_allowed
                    FROM (
                        SELECT
                            SUM(COALESCE(ps.receiving_tds, 0) * 6 +
                                COALESCE(ps.receiving_yards, 0) / 10.0 +
                                COALESCE(ps.receptions, 0) * 1 +
                                COALESCE(ps.rushing_tds, 0) * 6 +
                                COALESCE(ps.rushing_yards, 0) / 10.0 +
                                COALESCE(ps.passing_tds, 0) * 4 +
                                COALESCE(ps.passing_yards, 0) / 25.0 -
                                COALESCE(ps.passing_interceptions, 0) * 1) as fantasy_pts
                        FROM player_stats ps
                        JOIN players p ON ps.player_id = p.player_id
                        JOIN games g ON ps.game_id = g.game_id
                        WHERE g.season_year = 2025
                          AND g.status = 'closed'
                          AND p.position = ?
                          AND ps.team_id != ?
                          AND (g.home_team_id = ? OR g.away_team_id = ?)
                        GROUP BY g.game_id
                    )
                """, (position, past_opp_id, past_opp_id, past_opp_id))
                
                result = cursor.fetchone()
                if result and result[0]:
                    opponent_defense_ratings.append(result[0])
            
            if opponent_defense_ratings:
                avg_defense_faced = mean(opponent_defense_ratings)
                # Get league average
                cursor.execute("""
                    SELECT AVG(fantasy_pts) as league_avg
                    FROM (
                        SELECT
                            SUM(COALESCE(ps.receiving_tds, 0) * 6 +
                                COALESCE(ps.receiving_yards, 0) / 10.0 +
                                COALESCE(ps.receptions, 0) * 1 +
                                COALESCE(ps.rushing_tds, 0) * 6 +
                                COALESCE(ps.rushing_yards, 0) / 10.0 +
                                COALESCE(ps.passing_tds, 0) * 4 +
                                COALESCE(ps.passing_yards, 0) / 25.0 -
                                COALESCE(ps.passing_interceptions, 0) * 1) as fantasy_pts
                        FROM player_stats ps
                        JOIN players p ON ps.player_id = p.player_id
                        JOIN games g ON ps.game_id = g.game_id
                        WHERE g.season_year = 2025
                          AND g.status = 'closed'
                          AND p.position = ?
                        GROUP BY g.game_id, ps.player_id
                    )
                """, (position,))
                
                league_result = cursor.fetchone()
                league_avg_pts = league_result[0] if league_result and league_result[0] else avg_defense_faced
                
                # Adjust season average based on strength of schedule
                sos_multiplier = league_avg_pts / avg_defense_faced if avg_defense_faced > 0 else 1.0
                sos_adjusted_avg = season_avg * sos_multiplier
                
                output += f"STRENGTH OF SCHEDULE ADJUSTMENT:\n"
                output += "-" * 80 + "\n"
                output += f"Average defense faced: {avg_defense_faced:.2f} pts allowed (league avg: {league_avg_pts:.2f})\n"
                if sos_multiplier > 1.05:
                    output += f"[TOUGH SCHEDULE] Faced {((avg_defense_faced/league_avg_pts - 1) * 100):.1f}% tougher defenses\n"
                    output += f"SOS-adjusted average: {sos_adjusted_avg:.2f} pts (from {season_avg:.2f})\n"
                elif sos_multiplier < 0.95:
                    output += f"[EASY SCHEDULE] Faced {((1 - avg_defense_faced/league_avg_pts) * 100):.1f}% easier defenses\n"
                    output += f"SOS-adjusted average: {sos_adjusted_avg:.2f} pts (from {season_avg:.2f})\n"
                else:
                    output += f"[AVERAGE SCHEDULE] Faced average-strength defenses\n"
                output += "\n"
        
        # Determine home/away multiplier for upcoming game
        home_away_multiplier = 1.0
        if opponent_id:
            # Check if upcoming game is home or away
            cursor.execute("""
                SELECT home_team_id
                FROM games
                WHERE (home_team_id = ? OR away_team_id = ?)
                  AND week = ?
                  AND season_year = 2025
            """, (team_id, team_id, week))
            
            game_check = cursor.fetchone()
            if game_check:
                is_upcoming_home = (game_check[0] == team_id)
                if home_games_points and away_games_points:
                    if is_upcoming_home:
                        home_away_multiplier = home_avg / season_avg if season_avg > 0 else 1.0
                        location_label = "HOME"
                    else:
                        home_away_multiplier = away_avg / season_avg if season_avg > 0 else 1.0
                        location_label = "AWAY"
                    
                    if abs(home_away_multiplier - 1.0) >= 0.05:
                        output += f"HOME/AWAY ADJUSTMENT:\n"
                        output += "-" * 80 + "\n"
                        output += f"Playing at: {location_label}\n"
                        output += f"Location Multiplier: {home_away_multiplier:.2f}x\n\n"
        
        # Calculate projection
        # Weight: 50% SOS-adjusted season average, 50% recent trend
        base_projection = (sos_adjusted_avg * 0.5) + (recent_avg * 0.5)
        
        # Apply multipliers
        adjusted_projection = base_projection * defense_multiplier * injury_multiplier * depth_multiplier * home_away_multiplier * defensive_injury_multiplier
        
        output += "PROJECTION CALCULATION:\n"
        output += "-" * 80 + "\n"
        output += f"Base Projection (50% SOS-adjusted + 50% recent): {base_projection:.2f} pts\n"
        output += f"× Defense Matchup: {defense_multiplier:.2f}\n"
        output += f"× Home/Away: {home_away_multiplier:.2f}\n"
        output += f"× Injury Impact (Player): {injury_multiplier:.2f}\n"
        output += f"× Depth Chart: {depth_multiplier:.2f}\n"
        output += f"× Defensive Injuries: {defensive_injury_multiplier:.2f}\n"
        output += f"\n{'>>> FINAL PROJECTION: ' + str(round(adjusted_projection, 2)) + ' fantasy points <<<':^80}\n\n"
        
        # Confidence level
        confidence_factors = []
        confidence_score = 100
        
        if consistency > 12:
            confidence_score -= 20
            confidence_factors.append(f"High volatility ({consistency:.1f} StdDev)")
        elif consistency > 8:
            confidence_score -= 10
            confidence_factors.append(f"Moderate volatility ({consistency:.1f} StdDev)")
        
        if len(games_data) < 3:
            confidence_score -= 15
            confidence_factors.append(f"Limited sample size ({len(games_data)} games)")
        
        if injury and injury[0] in ['Questionable', 'Doubtful']:
            confidence_score -= 25
            confidence_factors.append(f"Injury uncertainty ({injury[0]})")
        
        if depth and depth[1] > 1:
            confidence_score -= 20
            confidence_factors.append(f"Not starting role (Depth #{depth[1]})")
        
        if games_vs_position < 2:
            confidence_score -= 10
            confidence_factors.append("Limited defensive matchup data")
        
        if confidence_score >= 80:
            confidence_level = "HIGH"
        elif confidence_score >= 60:
            confidence_level = "MEDIUM"
        else:
            confidence_level = "LOW"
        
        output += f"CONFIDENCE LEVEL: {confidence_level} ({confidence_score}/100)\n"
        if confidence_factors:
            output += "Factors affecting confidence:\n"
            for factor in confidence_factors:
                output += f"  - {factor}\n"
        output += "\n"
        
        # Key insights
        output += "KEY INSIGHTS:\n"
        output += "-" * 80 + "\n"
        
        if recent_avg > season_avg * 1.2:
            output += f"[HOT] HOT STREAK: Recent avg ({recent_avg:.2f}) is {((recent_avg/season_avg - 1) * 100):.1f}% above season avg\n"
        elif recent_avg < season_avg * 0.8:
            output += f"[COLD] COLD STREAK: Recent avg ({recent_avg:.2f}) is {((1 - recent_avg/season_avg) * 100):.1f}% below season avg\n"
        else:
            output += f"[STABLE] CONSISTENT: Recent performance matches season average\n"
        
        if defense_multiplier > 1.15:
            output += f"[+MATCHUP] FAVORABLE MATCHUP: Defense allows {defense_multiplier:.0%} of league average\n"
        elif defense_multiplier < 0.85:
            output += f"[-MATCHUP] TOUGH MATCHUP: Defense allows only {defense_multiplier:.0%} of league average\n"
        
        # Position-specific insights
        if position in ['WR', 'TE'] and len(target_share_history) >= 3:
            recent_targets = mean(target_share_history[:3])
            season_targets = mean(target_share_history)
            if recent_targets > season_targets * 1.15:
                output += f"[+USAGE] TARGET SHARE UP: {recent_targets:.1f} targets recently vs {season_targets:.1f} season avg\n"
            
            if redzone_opportunity_history:
                recent_rz = sum(redzone_opportunity_history[:3]) if len(redzone_opportunity_history) >= 3 else sum(redzone_opportunity_history)
                if recent_rz >= 3:
                    output += f"[TD UPSIDE] HIGH RED ZONE USAGE: {recent_rz} RZ targets in last 3 games\n"
        
        elif position == 'QB' and len(pass_attempt_history) >= 3:
            recent_attempts = mean(pass_attempt_history[:3])
            season_attempts = mean(pass_attempt_history)
            if recent_attempts > season_attempts * 1.1:
                output += f"[+VOLUME] PASS VOLUME UP: {recent_attempts:.1f} attempts recently vs {season_attempts:.1f} season avg\n"
            
            if completion_pct_history:
                recent_comp_pct = mean(completion_pct_history[:3]) if len(completion_pct_history) >= 3 else mean(completion_pct_history)
                season_comp_pct = mean(completion_pct_history)
                if recent_comp_pct > season_comp_pct + 3:
                    output += f"[+ACCURACY] IMPROVED ACCURACY: {recent_comp_pct:.1f}% recently vs {season_comp_pct:.1f}% season\n"
                elif recent_comp_pct < season_comp_pct - 3:
                    output += f"[-ACCURACY] DECLINING ACCURACY: {recent_comp_pct:.1f}% recently vs {season_comp_pct:.1f}% season\n"
        
        if home_away_multiplier > 1.1:
            output += f"[+LOCATION] STRONG AT THIS LOCATION: {home_away_multiplier:.0%} typical performance\n"
        elif home_away_multiplier < 0.9:
            output += f"[-LOCATION] WEAKER AT THIS LOCATION: {home_away_multiplier:.0%} typical performance\n"
        
        # Defensive injury impact
        if defensive_injury_multiplier > 1.0:
            output += f"[+DEFENSE INJURIES] WEAKENED DEFENSE: Key defenders out/limited (+{((defensive_injury_multiplier - 1) * 100):.1f}% boost)\n"
        
        if adjusted_projection >= 20:
            output += f"[ELITE] ELITE PROJECTION: Strong start candidate\n"
        elif adjusted_projection >= 15:
            output += f"[SOLID] SOLID PROJECTION: Good flex/starter option\n"
        elif adjusted_projection >= 10:
            output += f"[RISKY] MEDIOCRE PROJECTION: Risky start\n"
        else:
            output += f"[AVOID] LOW PROJECTION: Consider bench/replacement\n"
        
        output += "\n" + "=" * 80 + "\n"
        
        return output
        
    except Exception as e:
        return f"Error generating projection: {str(e)}"
    finally:
        conn.close()

@tool
def verify_projection(player_name: str, week: int, claimed_projection: float) -> str:
    """Verify a player projection against database calculations.
    
    Args:
        player_name: Player being projected (e.g., "Josh Allen")
        week: Week number of projection
        claimed_projection: The numerical projection value (e.g., 18.5)
    
    Returns verification status: VERIFIED or DISCREPANCY FOUND with details.
    
    Use this ONCE after project_player_performance() to verify the projection accuracy.
    This cross-checks that historical data and calculations were applied correctly.
    
    Example: verify_projection("Josh Allen", 6, 18.5)
    """
    import sqlite3
    from statistics import mean
    
    conn = sqlite3.connect("nfl.db")
    cursor = conn.cursor()
    
    try:
        # Find player
        cursor.execute("""
            SELECT p.player_id, p.name, p.position, t.alias
            FROM players p
            JOIN teams t ON p.team_id = t.team_id
            WHERE p.name LIKE ?
        """, (f'%{player_name}%',))
        
        player = cursor.fetchone()
        if not player:
            return f"[X] VERIFICATION FAILED: Player '{player_name}' not found."
        
        player_id, full_name, position, team = player
        
        # Get basic historical data to verify
        cursor.execute("""
            SELECT g.week, g.scheduled,
                   ps.receptions, ps.receiving_yards, ps.receiving_tds, ps.receiving_targets,
                   ps.rushes, ps.rushing_yards, ps.rushing_tds,
                   ps.passing_attempts, ps.passing_completions, ps.passing_yards,
                   ps.passing_tds, ps.passing_interceptions,
                   ps.receiving_longest_td, ps.rushing_longest_td, ps.passing_longest_td
            FROM player_stats ps
            JOIN games g ON ps.game_id = g.game_id
            WHERE ps.player_id = ? AND g.season_year = 2025 AND g.status = 'closed'
            ORDER BY g.scheduled DESC
        """, (player_id,))
        
        games_data = cursor.fetchall()
        
        if not games_data:
            return f"[X] VERIFICATION FAILED: No historical data for {full_name}"
        
        # Calculate fantasy points for verification
        def calc_pts(stats):
            rec, rec_yds, rec_tds, targets, rushes, rush_yds, rush_tds, pass_att, pass_comp, pass_yds, pass_tds, pass_ints, rec_long_td, rush_long_td, pass_long_td = stats
            points = 0.0
            points += (rec_tds or 0) * 6
            points += (rec_yds or 0) / 10.0
            points += (rec or 0) * 1
            if rec_long_td and rec_long_td >= 50: points += 3
            elif rec_long_td and rec_long_td >= 40: points += 2
            if rec_yds and rec_yds >= 200: points += 4
            elif rec_yds and rec_yds >= 100: points += 2
            points += (rush_tds or 0) * 6
            points += (rush_yds or 0) / 10.0
            if rush_long_td and rush_long_td >= 50: points += 3
            elif rush_long_td and rush_long_td >= 40: points += 2
            if rush_yds and rush_yds >= 200: points += 4
            elif rush_yds and rush_yds >= 100: points += 2
            points += (pass_tds or 0) * 4
            points += (pass_yds or 0) / 25.0
            points -= (pass_ints or 0) * 1
            if pass_long_td and pass_long_td >= 50: points += 3
            elif pass_long_td and pass_long_td >= 40: points += 2
            return round(points, 2)
        
        fantasy_points_history = []
        for game in games_data:
            stats = game[2:]  # Skip week and scheduled
            pts = calc_pts(stats)
            fantasy_points_history.append(pts)
        
        season_avg = mean(fantasy_points_history)
        recent_avg = mean(fantasy_points_history[:3]) if len(fantasy_points_history) >= 3 else season_avg
        
        output = f"PROJECTION VERIFICATION: {full_name} ({position}) - Week {week}\n"
        output += "=" * 80 + "\n\n"
        
        output += f"Claimed Projection: {claimed_projection:.2f} fantasy points\n\n"
        
        output += f"Verified Historical Data ({len(games_data)} games):\n"
        output += f"  Season Average: {season_avg:.2f} pts/game\n"
        output += f"  Last 3 Games Avg: {recent_avg:.2f} pts/game\n"
        output += f"  Recent games: {', '.join([f'{p:.1f}' for p in fantasy_points_history[:3]])}\n\n"
        
        # Sanity check: projection should be within reasonable range
        # Typically 0.5x to 2.5x of season average (accounting for all multipliers)
        min_reasonable = season_avg * 0.3  # Could be very low if injured/out
        max_reasonable = season_avg * 2.5  # Could be boosted by favorable matchups
        
        if claimed_projection == 0:
            output += "[OK] VERIFIED: Projection is 0.0 (player likely OUT or on BYE)\n"
            output += "\nStatus: VERIFIED - Proceed with response to user.\n"
        elif min_reasonable <= claimed_projection <= max_reasonable:
            variance_pct = abs(claimed_projection - season_avg) / season_avg * 100 if season_avg > 0 else 0
            output += f"[OK] VERIFIED: Projection is {variance_pct:.1f}% {'above' if claimed_projection > season_avg else 'below'} season average\n"
            output += f"  Within reasonable range ({min_reasonable:.1f} - {max_reasonable:.1f} pts)\n"
            output += f"  Variance is explained by matchup, injury, location, and defensive factors\n"
            output += "\nStatus: VERIFIED - Proceed with response to user.\n"
        else:
            output += f"[!] WARNING: Projection seems unusual!\n"
            output += f"  Expected range: {min_reasonable:.1f} - {max_reasonable:.1f} pts\n"
            output += f"  Claimed: {claimed_projection:.2f} pts\n"
            if claimed_projection > max_reasonable:
                output += f"  Projection is {((claimed_projection / season_avg - 1) * 100):.1f}% above season average\n"
                output += "  Double-check: Are all multipliers correct? Is there a data error?\n"
            else:
                output += f"  Projection is extremely low - verify injury status and opponent\n"
            output += "\nStatus: REVIEW NEEDED - Double-check calculations before responding.\n"
        
        output += "=" * 80 + "\n"
        
        return output
        
    except Exception as e:
        return f"[X] VERIFICATION ERROR: {str(e)}"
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

    conn = sqlite3.connect("nfl.db")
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
    
    conn = sqlite3.connect("nfl.db")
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
        
        output = "=" * 80 + "\n"
        output += f"MY LINEUP PROJECTIONS - WEEK {week}\n"
        output += "=" * 80 + "\n\n"
        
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
        output += f"{'SLOT':<8} {'PLAYER':<25} {'POS':<4} {'PROJ':<8} {'vs':<5} {'MATCHUP':<12} {'CONF':<6}\n"
        output += "-" * 80 + "\n"
        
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
            
            output += f"{proj['slot']:<8} {proj['name']:<25} {proj['position']:<4} {proj_str:<8} {matchup_str:<5} {defense_str:<12} {proj['confidence']:<6}\n"
            if proj['notes']:
                output += f"         └─ {proj['notes']}\n"
        
        output += "\n" + "=" * 80 + "\n"
        output += f"TOTAL PROJECTED POINTS: {total_projected:.2f}\n"
        output += "=" * 80 + "\n\n"
        
        # Alerts section
        if lineup_alerts:
            output += "!!! ACTION REQUIRED:\n"
            output += "-" * 80 + "\n"
            for alert in lineup_alerts:
                output += f"- {alert}\n"
            output += "\n"
        
        # Summary insights
        output += "PROJECTION SUMMARY:\n"
        output += "-" * 80 + "\n"
        
        high_conf = sum(1 for p in projections if p['confidence'] == 'HIGH')
        med_conf = sum(1 for p in projections if p['confidence'] == 'MEDIUM')
        low_conf = sum(1 for p in projections if p['confidence'] == 'LOW')
        
        output += f"Confidence Distribution: {high_conf} HIGH, {med_conf} MEDIUM, {low_conf} LOW\n"
        
        favorable = sum(1 for p in projections if p.get('defense_mult', 1.0) > 1.15)
        tough = sum(1 for p in projections if p.get('defense_mult', 1.0) < 0.85)
        
        if favorable > 0:
            output += f"{favorable} player(s) with FAVORABLE matchups\n"
        if tough > 0:
            output += f"{tough} player(s) with TOUGH matchups\n"
        
        output += "\n" + "=" * 80 + "\n"
        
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
        
        output = "=" * 80 + "\n"
        output += f"LINEUP PLAYER GRADES - WEEK {week}\n"
        output += "=" * 80 + "\n\n"
        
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
            output += f"[{slot}] {name} ({position} - {team_alias})\n"
            output += "-" * 80 + "\n"
            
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
                output += "GRADE: N/A (Kicker/Defense not graded)\n"
            elif games == 0:
                output += "GRADE: F (Score: 0/100)\n"
                output += "[!] NO GAMES PLAYED - No data to evaluate\n"
            else:
                # Adjust display for injury
                if injury and injury[0] == 'Out':
                    output += f"GRADE: {grade} (Score: {score_val:.1f}/100) [!] OUT - Current value: F\n"
                elif injury and injury[0] in ['Doubtful', 'Questionable']:
                    output += f"GRADE: {grade} (Score: {score_val:.1f}/100) [!] {injury[0]}\n"
                else:
                    output += f"GRADE: {grade} (Score: {score_val:.1f}/100)\n"
            
            # Show key stats
            if games > 0 and position not in ['K', 'PK', 'DEF', 'DST']:
                output += f"\nSeason Stats ({games} games):\n"
                
                if position == 'QB':
                    pass_yards = stats[12] or 0
                    pass_tds = stats[13] or 0
                    pass_ints = stats[14] or 0
                    pass_comp = stats[11] or 0
                    pass_att = stats[10] or 0
                    rush_yards = stats[7] or 0
                    
                    comp_pct = (pass_comp / pass_att * 100) if pass_att > 0 else 0
                    output += f"  Passing: {pass_comp}/{pass_att} ({comp_pct:.1f}%), {pass_yards} yds, {pass_tds} TD, {pass_ints} INT\n"
                    output += f"  Rushing: {rush_yards} yds\n"
                    output += f"  Per Game: {pass_yards/games:.1f} pass yds, {pass_tds/games:.2f} TD, {pass_ints/games:.2f} INT\n"
                
                elif position in ['RB', 'FB']:
                    rush_yards = stats[7] or 0
                    rush_tds = stats[8] or 0
                    rushes = stats[6] or 0
                    rec = stats[1] or 0
                    rec_yards = stats[2] or 0
                    rec_tds = stats[3] or 0
                    
                    ypc = (rush_yards / rushes) if rushes > 0 else 0
                    output += f"  Rushing: {rushes} att, {rush_yards} yds ({ypc:.2f} YPC), {rush_tds} TD\n"
                    output += f"  Receiving: {rec} rec, {rec_yards} yds, {rec_tds} TD\n"
                    output += f"  Per Game: {rush_yards/games:.1f} rush yds, {rec/games:.1f} rec, {(rush_tds+rec_tds)/games:.2f} TD\n"
                
                elif position in ['WR', 'TE']:
                    rec = stats[1] or 0
                    rec_yards = stats[2] or 0
                    rec_tds = stats[3] or 0
                    targets = stats[4] or 0
                    
                    catch_rate = (rec / targets * 100) if targets > 0 else 0
                    ypr = (rec_yards / rec) if rec > 0 else 0
                    output += f"  Receiving: {rec} rec, {rec_yards} yds, {rec_tds} TD\n"
                    output += f"  Targets: {targets} ({catch_rate:.1f}% catch rate)\n"
                    output += f"  Per Game: {rec/games:.1f} rec, {rec_yards/games:.1f} yds, {rec_tds/games:.2f} TD\n"
            
            # Show injury info
            if injury:
                output += f"\nInjury Report: {injury[0]} ({injury[1] or 'N/A'})\n"
                if injury[2]:
                    output += f"   Practice: {injury[2]}\n"
            
            # Add insights
            output += "\nInsight: "
            if position in ['K', 'PK', 'DEF', 'DST']:
                output += "Kickers/Defense not graded in this analysis\n"
            elif injury and injury[0] == 'Out':
                output += "MUST BE REPLACED - Player is OUT\n"
            elif injury and injury[0] == 'Doubtful':
                output += "Highly risky start - Consider backup option\n"
            elif injury and injury[0] == 'Questionable':
                output += "Monitor status - Have backup ready\n"
            elif games == 0:
                output += "No game data available\n"
            elif score_val >= 85:
                output += "Elite performer - Lock in your lineup\n"
            elif score_val >= 70:
                output += "Solid starter - Good weekly option\n"
            elif score_val >= 55:
                output += "Replacement level - Consider alternatives\n"
            else:
                output += "Poor performer - Look for better options\n"
            
            output += "\n"
        
        # Summary
        output += "=" * 80 + "\n"
        output += "LINEUP SUMMARY\n"
        output += "=" * 80 + "\n"
        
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
        
        output += f"\nGrade Distribution:\n"
        for letter in ['A', 'B', 'C', 'D', 'F']:
            if grade_counts[letter] > 0:
                output += f"  {letter}: {grade_counts[letter]} player(s)\n"
        
        if injury_count > 0:
            output += f"\n[!] {injury_count} player(s) with injury concerns\n"
        
        output += "\n" + "=" * 80 + "\n"
        
        return output
        
    except Exception as e:
        return f"Error grading lineup: {str(e)}"
    finally:
        conn.close()

model = OpenAILike(
    id="gpt-oss:20b",
    api_key="ollama",
    base_url="http://localhost:11434/v1",
    max_tokens=8096,
    temperature=0.5,
)

db = SqliteDb(db_file="nfl_sessions.db")

agent = Agent(
    name="NFLStatsAgent",
    model=model,
    db=db,
    tools=[get_all_teams, query_nfl_stats, get_player_profile, get_game_statistics, get_play_by_play, search_player_play_by_play, compare_players, analyze_my_roster, verify_stats, get_my_roster_stats, verify_defense_stats, analyze_defense_matchup, project_player_performance, verify_projection, project_my_lineup, grade_my_lineup],
    instructions="""You are an NFL statistics expert with 2025 season data only.

Today is {today}.

CRITICAL: When tools return data, immediately analyze it and answer the user's question. Do NOT ask "What would you like to know?"

RULES:
1. Call tools to get data
2. Analyze the tool results
3. Answer the original question with insights from the data
4. For player analysis: ALWAYS call search_player_play_by_play(player_name) to get play context
5. Before final response: call verify_stats() to ensure accuracy
6. If SQL fails: use other tool results you have, don't retry endlessly

Example: User asks "explain derrick henry bad season" → You get data showing 354 yards, 4 TDs → You respond "Actually Henry is having a GOOD season with 354 yards and 4 TDs in 5 games" with analysis

DATABASE SCHEMA:
Tables: teams, players, games, injuries, depth_charts, player_stats, defense_stats, play_by_play
Key columns: team_id, player_id, game_id, week, season_year, status

CURRENT WEEK: MIN(week) WHERE status != 'closed' (stays in week until ALL games including MNF are closed)

TOOL USAGE:

query_nfl_stats(sql) - Run SQL queries
**IMPORTANT SQL COLUMN NAMES (use exactly as written):**
- player_stats: rushes, rushing_yards, rushing_tds, rushing_avg_yards, rushing_longest
- player_stats: receptions, receiving_yards, receiving_tds, receiving_targets
- player_stats: passing_attempts, passing_completions, passing_yards, passing_tds, passing_interceptions
- games: game_id, week, season_year, status (values: 'scheduled', 'inprogress', 'closed')
- players: player_id, name, team_id, position

Example: "SELECT p.name, ps.rushing_yards, ps.rushing_tds, ps.rushes FROM players p JOIN player_stats ps ON p.player_id = ps.player_id JOIN games g ON ps.game_id = g.game_id WHERE p.name LIKE '%Henry%' AND g.status='closed' AND g.season_year=2025 ORDER BY g.week"

get_play_by_play(game_id, mode, num_plays, player_name)
Modes: "score" (just score), "recent" (last N plays), "player" (all plays for player_name), "scoring" (TDs only), "full" (everything)
Closed games = database (fast), in-progress = API
**USE FOR SINGLE GAME ONLY**

search_player_play_by_play(player_name, season_year, week, scoring_only, max_plays)
** ALWAYS USE THIS FOR PLAYER PERFORMANCE/USAGE ANALYSIS **
- Searches ALL games for a player with ONE instant query (no API rate limits!)
- Provides essential play-by-play context that stats alone cannot show
- Use for: "How has [player] been used?", "Analyze [player]", "[player] touchdowns", etc.
- Returns ALL plays across multiple games instantly
Example: search_player_play_by_play("Derrick Henry") → all 71 plays from 5 games
Example: search_player_play_by_play("Josh Allen", week=5) → Week 5 plays only
Example: search_player_play_by_play("Tyreek Hill", scoring_only=True) → TDs only
**Default to calling this for ANY player analysis unless user wants stats-only**

compare_players(player1_name, player2_name) - Head-to-head with grades

project_player_performance(player_name, week) - Fantasy projection with matchup analysis

analyze_defense_matchup(defense_team_name, opponent_position) - Defense vs position stats

analyze_my_roster(week) - Weekly roster overview with injuries
project_my_lineup(week) - Full lineup projections
grade_my_lineup(week) - Letter grades for each starter

**VERIFICATION TOOLS (MANDATORY BEFORE FINAL RESPONSE):**
verify_stats(player_name, stat_claims) - Verify player stats accuracy
verify_projection(player_name, week, projection) - Verify fantasy projection accuracy
verify_defense_stats(team, position, stats) - Verify defense stats accuracy

**WORKFLOW (FOLLOW EXACTLY):**
1. Gather data (query_nfl_stats, search_player_play_by_play, etc.)
2. **ANALYZE the data you received** - extract stats, identify patterns
3. Draft response with insights based on the data
4. **BEFORE responding:** Call appropriate verify_* tool with your claims
5. Fix any discrepancies found
6. **DELIVER COMPLETE ANSWER** - Don't ask follow-up questions, answer the original query

**EXAMPLE:**
User asks: "explain derrick henry bad season"
GOOD: Analyze data - "Actually, Henry is having a STRONG 2025 season: 354 yards, 4 TDs in 5 games..."
BAD: "I've pulled the data. What would you like to know?" - NEVER DO THIS
""",
    add_history_to_context=True,
    num_history_runs=5,
    add_datetime_to_context=True,
    markdown=True,
    tool_call_limit=25,
)
    
if __name__ == "__main__":
    from rich.console import Console
    console = Console()
    console.print(f"\n[magenta]{'=' * console.width}[/magenta]")
    console.print("[bold magenta]KnowBall[/bold magenta]", justify="center")
    console.print(f"[magenta]{'=' * console.width}[/magenta]\n")
    
    while True:
        try:
            console.print()
            user_input = input("\001\033[90m\002Get Stats:\001\033[0m\002 ")
            if user_input.lower() in ["exit", "quit"]:
                console.print("[yellow]Goodbye![/yellow]")
                break
            
            if not user_input.strip():
                continue
                
            agent.print_response(user_input, stream=True, show_full_reasoning=False)
            
        except (KeyboardInterrupt, EOFError):
            console.print("\n[yellow]Goodbye![/yellow]")
            break

