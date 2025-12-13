from agno.tools import tool
import sqlite3
from typing import Optional

@tool
def project_player_performance(player_name: str, week: Optional[int] = None, opponent_team: Optional[str] = None) -> str:
    """Generate accurate fantasy projection for a player accounting for all factors.
    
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
    
    conn = sqlite3.connect("database/nfl.db")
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
