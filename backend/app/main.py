from fastapi import FastAPI, Depends
from fastapi.middleware.cors import CORSMiddleware
from backend.app.config import settings
from backend.app.database import initialize_database
import logging

# Import routers (to be created next)
from backend.app.documents.router import router as documents_router
from backend.app.courses.router import router as courses_router
from backend.app.tutor.router import router as tutor_router
from backend.app.quizzes.router import router as quizzes_router
from backend.app.progress.router import router as progress_router
from backend.app.auth.jwt import get_current_user
from backend.app.models import User

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s %(message)s')

app = FastAPI(
    title=settings.PROJECT_NAME,
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc"
)

@app.on_event("startup")
def startup():
    initialize_database()

# Enable CORS for the Next.js frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.CORS_ORIGINS.split(",") if origin.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register routers
app.include_router(documents_router, prefix="/documents", tags=["documents"])
app.include_router(courses_router, prefix="/courses", tags=["courses"])
app.include_router(tutor_router, prefix="/tutor", tags=["tutor"])
app.include_router(quizzes_router, prefix="/quizzes", tags=["quizzes"])
app.include_router(progress_router, prefix="/progress", tags=["progress"])

@app.get("/")
def read_root():
    return {
        "status": "healthy",
        "project": settings.PROJECT_NAME,
        "database": "PostgreSQL",
        "vector_search": "pgvector cosine distance"
    }

@app.get("/auth/me")
def read_profile(current_user: User = Depends(get_current_user)):
    return {"id": current_user.id, "email": current_user.email, "full_name": current_user.full_name}
