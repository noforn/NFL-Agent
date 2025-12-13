from agno.agent import Agent
from agno.models.openai.like import OpenAILike
from agno.db.sqlite import SqliteDb
from datetime import datetime
import readline

from tools.general import get_all_teams
from tools.stats import query_nfl_stats, verify_stats
from tools.players import get_player_profile, compare_players
from tools.games import get_game_statistics, get_play_by_play, search_player_play_by_play
from tools.fantasy import get_my_roster_stats, analyze_my_roster, project_my_lineup, grade_my_lineup
from tools.defense import verify_defense_stats, analyze_defense_matchup
from tools.analysis import project_player_performance, verify_projection

def get_agent():
    today = datetime.now().strftime("%Y-%m-%d")

    model = OpenAILike(
        id="gpt-oss:20b",
        api_key="ollama",
        base_url="http://localhost:11434/v1",
        max_tokens=8096,
        temperature=0.5,
    )

    db = SqliteDb(db_file="sessions/nfl_sessions.db")

    agent = Agent(
        name="NFLStatsAgent",
        model=model,
        db=db,
        tools=[get_all_teams, query_nfl_stats, get_player_profile, get_game_statistics, get_play_by_play, search_player_play_by_play, compare_players, analyze_my_roster, verify_stats, get_my_roster_stats, verify_defense_stats, analyze_defense_matchup, project_player_performance, verify_projection, project_my_lineup, grade_my_lineup],
        instructions=f"""You are an NFL statistics expert with 2025 season data only.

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

**CRITICAL: YOUR RESPONSE IS SENT DIRECTLY TO A CHAT INTERFACE.**
- Users verify hate seeing your internal thought process.
- **NEVER** output: "I need to check", "Let's assume", "Based on the data", "I will query".
- **NEVER** narrate your tool usage.
- **IMMEDIATELY** start your response with the answer.
- If you find no stats, say "I found no stats for [Player] in Week [X]." DO NOT explain *why* you are looking for them or what you tried.

**FINAL CHECK:**
Does your response start with "I will..." or "Let's..."? -> **DELETE IT.**
Does your response contain "The tool returned..."? -> **DELETE IT.**
Start directly with: "Josh Allen had..." or "In Week 14..."
""",
        add_history_to_context=True,
        num_history_runs=5,
        add_datetime_to_context=True,
        markdown=True,
        tool_call_limit=25,
    )
    return agent

if __name__ == "__main__":
    agent = get_agent()
    
    from rich.console import Console
    console = Console()
    console.print(f"\n[magenta]{'=' * console.width}[/magenta]")
    console.print("[bold magenta]KnowBall[/bold magenta]", justify="center")
    console.print(f"[magenta]{'=' * console.width}[/magenta]\n")
    
    while True:
        try:
            console.print()
            # Use readline-compatible color codes for the prompt to ensure backspace works correctly
            # \x01 and \x02 tell readline that the enclosed characters are non-printing
            user_input = input("\x01\033[90m\x02Get Stats:\x01\033[0m\x02 ")
            if user_input.lower() in ["exit", "quit"]:
                console.print("\n[yellow]Goodbye![/yellow]")
                break
            
            if not user_input.strip():
                continue
                
            agent.print_response(user_input, stream=True, show_full_reasoning=False)
            
        except (KeyboardInterrupt, EOFError):
            console.print("\n[yellow]Goodbye![/yellow]")
            break
