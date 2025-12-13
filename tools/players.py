from agno.tools import tool
import requests
import json
import sqlite3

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

    conn = sqlite3.connect("database/nfl.db")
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
