import dotenv
import logging
import os


def setup():
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )

    logger = logging.getLogger()

    # dotenv.load_dotenv() only loads variables if a .env file is FOUND.
    # It does NOT guarantee values are correctly parsed or override existing environment variables.
    #
    # Common failure case:
    # - System env already has MAX_TURNS=10 → overrides .env value (5)
    # - This leads to silent misconfiguration.
    #
    # ALWAYS validate critical envs explicitly after loading.

    logger.info(f"DOTENV READ: {dotenv.load_dotenv()}")
    logger.info(f"CWD: {os.getcwd()}")

    API_KEY = os.getenv("API_KEY", "Honey-Pot_Buildathon-123456")
    OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "gemma3:4b-it-qat")
    OLLAMA_MODEL_SMALL = os.getenv("OLLAMA_MODEL_SMALL", "gemma3:4b-it-qat")
    PORT = int(os.getenv("PORT", 8080))
    HOST = os.getenv("HOST", "0.0.0.0")
    MAX_TURNS = int(os.getenv("MAX_TURNS", 10))

    return API_KEY, OLLAMA_MODEL, OLLAMA_MODEL_SMALL, PORT, HOST, MAX_TURNS