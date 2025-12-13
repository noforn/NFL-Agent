# NFL Agent

A local-first NFL statistics assistant built with Flask and the Agno agent framework. The app combines a stylish chat UI, a SQLite-backed data lake, and specialized tools for play-by-play analysis, fantasy lineup grading, and defensive matchup scouting. Ask natural-language questions and get in-depth breakdowns powered by continuously refreshed Sportradar data.

![Chat interface](images/image1.png)
![Team and player data tools](images/image2.png)

## Features
- **Conversation UI**: Modern chat front end with session history, animated typing indicator, and markdown rendering for concise coaching tips or long-form scouting reports.
- **Natural-language analysis**: Ask for matchups, fantasy start/sit debates, film-style play breakdowns, or trend summaries and the agent synthesizes answers directly from the database without manual query writing.
- **Agent brain**: Agno-powered `NFLStatsAgent` backed by an OpenAI-compatible local model (defaults to `gpt-oss:20b` via Ollama) with persisted conversation history.
- **Data-grounded insights**: Stat checks, projection verification, and defensive matchup utilities keep responses tied to real-time league data pulled from Sportradar.
- **Rich toolset**: Helpers for team reference lookup, SQL-based stat queries, player comparisons, play-by-play context search, fantasy roster analysis, projection verification, and defensive matchup checks.
- **Local database**: SQLite schema covering teams, players, games, player stats, injuries, depth charts, defense stats, and play-by-play events.
- **Data sync scripts**: Utilities to initialize the schema and hydrate it with Sportradar data (teams, rosters, schedules, stats, play-by-play, defenses, injuries).
- **Web + CLI**: Flask server for the chat UI and an interactive terminal loop for quick prompts.

## Getting Started
### Prerequisites
- Python 3.10+
- Ollama running with the `gpt-oss:20b` model pulled, or another OpenAI-compatible endpoint
- Sportradar API key (`SPORTRADAR_API_KEY`) to populate the local database

### Installation
```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Prepare the database
Initialize the schema and ingest data from Sportradar (expects `SPORTRADAR_API_KEY` in your environment):
```bash
python setup_db.py
python sync_nfl_data.py  # pulls teams, players, schedules, stats, and play-by-play
```

### Run the web app
Start the Flask server (defaults to port 5000) with the local model endpoint listening on `http://localhost:11434/v1`:
```bash
python app.py
```
Open `http://localhost:5000` to chat with the agent. The chat endpoint lives at `/chat` and expects JSON `{ "message": "...", "session_id": "optional" }`.

### Use the CLI
Launch the terminal experience with streaming responses:
```bash
python nfl_agent.py
```
Type `exit` or `quit` to leave the session.

## Project Structure
- `app.py` – Flask server exposing the chat UI and API.
- `templates/index.html` – Single-page chat interface with sidebar history and markdown styling.
- `nfl_agent.py` – Agent bootstrapper wiring the model, SQLite history store, and all tools.
- `tools/` – Domain tools for stats queries, player comparisons, play-by-play retrieval, roster grading, projections, and defense analysis.
- `database/` – SQLite database files created by the setup and sync scripts.
- `images/` – UI snapshots used in this README.

## Configuration
Key environment variables:
- `SPORTRADAR_API_KEY` – Required to sync league data.
- `OLLAMA_HOST` / `base_url` overrides – Point the agent to a different OpenAI-compatible endpoint if not using the default.

## Notes
- Verification tools (`verify_stats`, `verify_projection`, `verify_defense_stats`) are called before answers to keep responses consistent with the data.
- When analyzing players, the agent prefers `search_player_play_by_play` for context-rich insights over box score-only summaries.
