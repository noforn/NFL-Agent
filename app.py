from flask import Flask, render_template, request, jsonify
from nfl_agent import get_agent
import logging

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = Flask(__name__)

# Initialize agent
try:
    agent = get_agent()
    logger.info("Agent initialized successfully.")
except Exception as e:
    logger.error(f"Failed to initialize agent: {e}")
    agent = None

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/chat', methods=['POST'])
def chat():
    if not agent:
        return jsonify({"error": "Agent not initialized"}), 500

    data = request.json
    user_message = data.get('message')
    session_id = data.get('session_id')

    if not user_message:
        return jsonify({"error": "No message provided"}), 400

    logger.info(f"Received message: {user_message} for session: {session_id}")

    try:
        # Run agent
        response = agent.run(user_message, stream=False, session_id=session_id)
        
        # Extract content
        content = getattr(response, 'content', str(response))
        
        return jsonify({"response": content})
    except Exception as e:
        logger.error(f"Error during chat: {e}")
        return jsonify({"error": str(e)}), 500

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)
