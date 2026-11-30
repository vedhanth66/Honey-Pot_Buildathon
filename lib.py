import logging
import os

import dotenv


def setup():
    """Load configuration from .env / environment. Fails fast on a missing API key."""
    logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    dotenv.load_dotenv()

    api_key = os.getenv("API_KEY")
    if not api_key:
        raise RuntimeError("API_KEY must be set (see .env.example)")
    llm_model = os.getenv("LLM_MODEL_NAME", "kr/qwen3-coder-next")
    llm_model_small = os.getenv("LLM_MODEL_SMALL", llm_model)
    port = int(os.getenv("PORT", 8080))
    host = os.getenv("HOST", "127.0.0.1")
    max_turns = int(os.getenv("MAX_TURNS", 10))
    return api_key, llm_model, llm_model_small, port, host, max_turns
