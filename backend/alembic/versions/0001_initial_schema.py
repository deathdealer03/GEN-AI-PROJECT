"""Initial PostgreSQL schema with pgvector."""
from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None

def upgrade():
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table("users", sa.Column("id", sa.String(), primary_key=True), sa.Column("email", sa.String(), nullable=False, unique=True), sa.Column("full_name", sa.String()), sa.Column("created_at", sa.DateTime()))
    op.create_index("ix_users_id", "users", ["id"])
    op.create_index("ix_users_email", "users", ["email"])
    op.create_table("documents", sa.Column("id", sa.String(), primary_key=True), sa.Column("user_id", sa.String(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False), sa.Column("filename", sa.String(), nullable=False), sa.Column("file_type", sa.String(), nullable=False), sa.Column("storage_path", sa.String(), nullable=False), sa.Column("status", sa.String(), nullable=False), sa.Column("failure_reason", sa.Text()), sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"), sa.Column("created_at", sa.DateTime()))
    op.create_index("ix_documents_id", "documents", ["id"])
    op.create_index("ix_documents_user_status", "documents", ["user_id", "status"])
    op.create_table("chunks", sa.Column("id", sa.String(), primary_key=True), sa.Column("document_id", sa.String(), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False), sa.Column("text", sa.Text(), nullable=False), sa.Column("page_number", sa.Integer()), sa.Column("section_title", sa.String()), sa.Column("embedding", Vector(768), nullable=False), sa.Column("metadata_json", sa.JSON()))
    op.create_index("ix_chunks_id", "chunks", ["id"])
    op.create_index("ix_chunks_document_page", "chunks", ["document_id", "page_number"])
    op.create_index("ix_chunks_embedding_hnsw", "chunks", ["embedding"], postgresql_using="hnsw", postgresql_ops={"embedding": "vector_cosine_ops"})
    op.create_table("courses", sa.Column("id", sa.String(), primary_key=True), sa.Column("user_id", sa.String(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False), sa.Column("title", sa.String(), nullable=False), sa.Column("description", sa.Text()), sa.Column("document_ids", sa.JSON()), sa.Column("created_at", sa.DateTime()))
    op.create_index("ix_courses_id", "courses", ["id"])
    op.create_index("ix_courses_user_id", "courses", ["user_id"])
    op.create_table("lessons", sa.Column("id", sa.String(), primary_key=True), sa.Column("course_id", sa.String(), sa.ForeignKey("courses.id", ondelete="CASCADE"), nullable=False), sa.Column("module_title", sa.String(), nullable=False), sa.Column("lesson_title", sa.String(), nullable=False), sa.Column("objective", sa.Text(), nullable=False), sa.Column("content", sa.Text(), nullable=False), sa.Column("practice_questions", sa.JSON()), sa.Column("source_chunk_ids", sa.JSON()))
    op.create_index("ix_lessons_id", "lessons", ["id"])
    op.create_table("questions", sa.Column("id", sa.String(), primary_key=True), sa.Column("lesson_id", sa.String(), sa.ForeignKey("lessons.id", ondelete="CASCADE"), nullable=False), sa.Column("question_text", sa.Text(), nullable=False), sa.Column("type", sa.String()), sa.Column("options", sa.JSON()), sa.Column("correct_answer", sa.String(), nullable=False), sa.Column("explanation", sa.Text()), sa.Column("topic", sa.String(), nullable=False), sa.Column("difficulty", sa.String()), sa.Column("source_chunk_ids", sa.JSON()))
    op.create_index("ix_questions_id", "questions", ["id"])
    op.create_index("ix_questions_topic", "questions", ["topic"])
    op.create_table("attempts", sa.Column("id", sa.String(), primary_key=True), sa.Column("user_id", sa.String(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False), sa.Column("lesson_id", sa.String(), sa.ForeignKey("lessons.id", ondelete="CASCADE"), nullable=False), sa.Column("score", sa.Float(), nullable=False), sa.Column("answers", sa.JSON(), nullable=False), sa.Column("created_at", sa.DateTime()))
    op.create_index("ix_attempts_id", "attempts", ["id"])
    op.create_index("ix_attempts_user_id", "attempts", ["user_id"])
    op.create_table("mastery", sa.Column("id", sa.String(), primary_key=True), sa.Column("user_id", sa.String(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False), sa.Column("topic", sa.String(), nullable=False), sa.Column("score", sa.Float()), sa.Column("updated_at", sa.DateTime()), sa.UniqueConstraint("user_id", "topic", name="uq_mastery_user_topic"))
    op.create_index("ix_mastery_id", "mastery", ["id"])
    op.create_index("ix_mastery_topic", "mastery", ["topic"])
    op.create_table("events", sa.Column("id", sa.String(), primary_key=True), sa.Column("user_id", sa.String(), sa.ForeignKey("users.id", ondelete="CASCADE")), sa.Column("event_type", sa.String(), nullable=False), sa.Column("description", sa.Text()), sa.Column("created_at", sa.DateTime()))
    op.create_index("ix_events_id", "events", ["id"])

def downgrade():
    for table in ["events", "mastery", "attempts", "questions", "lessons", "courses", "chunks", "documents", "users"]:
        op.drop_table(table)
