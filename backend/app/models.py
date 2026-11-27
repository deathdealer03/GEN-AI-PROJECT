from sqlalchemy import Column, String, Integer, Float, DateTime, ForeignKey, Text, JSON, Index, UniqueConstraint
from sqlalchemy.orm import relationship
from pgvector.sqlalchemy import Vector
from datetime import datetime
import uuid

from backend.app.database import Base

def generate_uuid():
    return str(uuid.uuid4())

class User(Base):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("email", name="users_email_key"),)
    
    # ID corresponds to Supabase user UUID (sub claim)
    id = Column(String, primary_key=True, index=True)
    email = Column(String, nullable=False)
    full_name = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    
    documents = relationship("Document", back_populates="user", cascade="all, delete-orphan")
    courses = relationship("Course", back_populates="user", cascade="all, delete-orphan")
    attempts = relationship("Attempt", back_populates="user", cascade="all, delete-orphan")
    masteries = relationship("Mastery", back_populates="user", cascade="all, delete-orphan")

class Document(Base):
    __tablename__ = "documents"
    
    id = Column(String, primary_key=True, default=generate_uuid, index=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    filename = Column(String, nullable=False)
    file_type = Column(String, nullable=False) # "pdf", "txt", "md"
    storage_path = Column(String, nullable=False)
    status = Column(String, nullable=False, default="queued") # queued, processing, retrying, completed, failed
    failure_reason = Column(Text, nullable=True)
    retry_count = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    
    user = relationship("User", back_populates="documents")
    chunks = relationship("Chunk", back_populates="document", cascade="all, delete-orphan")

Index("ix_documents_user_status", Document.user_id, Document.status)

class Chunk(Base):
    __tablename__ = "chunks"
    
    id = Column(String, primary_key=True, default=generate_uuid, index=True)
    document_id = Column(String, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False)
    text = Column(Text, nullable=False)
    page_number = Column(Integer, nullable=True)
    section_title = Column(String, nullable=True)
    embedding = Column(Vector(768), nullable=False)
    metadata_json = Column(JSON, default=dict)
    
    document = relationship("Document", back_populates="chunks")

Index("ix_chunks_document_page", Chunk.document_id, Chunk.page_number)

class Course(Base):
    __tablename__ = "courses"
    
    id = Column(String, primary_key=True, default=generate_uuid, index=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    title = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    document_ids = Column(JSON, default=list) # List[str] of source document IDs
    created_at = Column(DateTime, default=datetime.utcnow)
    
    user = relationship("User", back_populates="courses")
    lessons = relationship("Lesson", back_populates="course", cascade="all, delete-orphan")

Index("ix_courses_user_id", Course.user_id)

class Lesson(Base):
    __tablename__ = "lessons"
    
    id = Column(String, primary_key=True, default=generate_uuid, index=True)
    course_id = Column(String, ForeignKey("courses.id", ondelete="CASCADE"), nullable=False)
    module_title = Column(String, nullable=False)
    module_description = Column(Text, nullable=False, default="")
    module_order = Column(Integer, nullable=False, default=0)
    lesson_title = Column(String, nullable=False)
    lesson_order = Column(Integer, nullable=False, default=0)
    objective = Column(Text, nullable=False)
    content = Column(Text, nullable=False) # Markdown content
    practice_questions = Column(JSON, nullable=True) # Optional mini-practice questions
    source_chunk_ids = Column(JSON, default=list) # List[str] of chunk IDs used
    
    course = relationship("Course", back_populates="lessons")
    questions = relationship("Question", back_populates="lesson", cascade="all, delete-orphan")
    attempts = relationship("Attempt", back_populates="lesson", cascade="all, delete-orphan")

Index("ix_lessons_course_id", Lesson.course_id)

class Question(Base):
    __tablename__ = "questions"
    
    id = Column(String, primary_key=True, default=generate_uuid, index=True)
    lesson_id = Column(String, ForeignKey("lessons.id", ondelete="CASCADE"), nullable=False)
    question_text = Column(Text, nullable=False)
    type = Column(String, default="multiple_choice") # "multiple_choice" or "short_answer"
    options = Column(JSON, nullable=True) # List[str] if multiple_choice
    correct_answer = Column(String, nullable=False)
    explanation = Column(Text, nullable=True)
    topic = Column(String, index=True, nullable=False)
    difficulty = Column(String, default="medium") # "easy", "medium", "hard"
    source_chunk_ids = Column(JSON, default=list) # Chunks validating this question
    
    lesson = relationship("Lesson", back_populates="questions")

Index("ix_questions_lesson_id", Question.lesson_id)

class Attempt(Base):
    __tablename__ = "attempts"
    
    id = Column(String, primary_key=True, default=generate_uuid, index=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    lesson_id = Column(String, ForeignKey("lessons.id", ondelete="CASCADE"), nullable=False)
    score = Column(Float, nullable=False) # 0.0 to 1.0
    answers = Column(JSON, nullable=False) # Dict[question_id, response_text]
    created_at = Column(DateTime, default=datetime.utcnow)
    
    user = relationship("User", back_populates="attempts")
    lesson = relationship("Lesson", back_populates="attempts")

Index("ix_attempts_user_created", Attempt.user_id, Attempt.created_at)

class Mastery(Base):
    __tablename__ = "mastery"
    
    id = Column(String, primary_key=True, default=generate_uuid, index=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    topic = Column(String, index=True, nullable=False)
    score = Column(Float, default=0.0) # 0.0 to 1.0
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    __table_args__ = (UniqueConstraint("user_id", "topic", name="uq_mastery_user_topic"),)
    
    user = relationship("User", back_populates="masteries")

class Event(Base):
    __tablename__ = "events"
    
    id = Column(String, primary_key=True, default=generate_uuid, index=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=True)
    event_type = Column(String, nullable=False) # "upload", "generate_course", "quiz_attempt", etc.
    description = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
