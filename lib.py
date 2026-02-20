import dotenv
import logging
import os


def setup():
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )

    print("DOTENV READ: ", dotenv.load_dotenv())
    print(os.getcwd())