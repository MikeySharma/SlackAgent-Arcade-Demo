from dotenv import load_dotenv

load_dotenv()  # <-- loads .env automatically

from archer.server import create_fastapi_app


app = create_fastapi_app()
