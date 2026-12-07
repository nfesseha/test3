from fastapi import FastAPI

from app.database import Base, engine
from app import models
from app.routers import router

Base.metadata.create_all(bind=engine)

app = FastAPI(title="University Laboratory Equipment Booking API", version="1.0.0")
app.include_router(router)


@app.get("/")
def root():
    return {"message": "University Laboratory Equipment Booking API", "docs": "/docs"}
