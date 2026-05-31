import logging
from fastapi import FastAPI
from dotenv import load_dotenv

load_dotenv()  
from app.routes import linear_triggers

logging.basicConfig(level=logging.INFO)

api_app = FastAPI()

@api_app.get("/healthcheck")
def healthcheck():
    return {"status": "ok"}

api_app.include_router(linear_triggers.router)

def main():
    import uvicorn
    uvicorn.run("app.main:api_app", host="0.0.0.0", port=8080, reload=True)