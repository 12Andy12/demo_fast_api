from fast_api.repository.database import Base, engine
from fastapi import FastAPI
from fast_api.api.v1.api import api_router

app = FastAPI()
app.include_router(api_router)

Base.metadata.create_all(bind=engine)

