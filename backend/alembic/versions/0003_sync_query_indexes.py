"""Synchronize query indexes with current model metadata.

Revision ID: 0003_sync_query_indexes
Revises: 0002_lesson_ordering
"""
from alembic import op

revision = "0003_sync_query_indexes"
down_revision = "0002_lesson_ordering"
branch_labels = None
depends_on = None


def upgrade():
    # Recent-attempt queries filter by user and order by creation time.
    op.drop_index("ix_attempts_user_id", table_name="attempts")
    op.create_index("ix_attempts_user_created", "attempts", ["user_id", "created_at"])

    # These foreign-key columns are used by course/lesson fetches and ORM
    # relationship loads; they were present in metadata but absent in 0001.
    op.create_index("ix_lessons_course_id", "lessons", ["course_id"])
    op.create_index("ix_questions_lesson_id", "questions", ["lesson_id"])

    # The named unique constraint remains the single email uniqueness rule.
    # Remove the redundant non-unique index originally created alongside it.
    op.drop_index("ix_users_email", table_name="users")


def downgrade():
    op.create_index("ix_users_email", "users", ["email"])
    op.drop_index("ix_questions_lesson_id", table_name="questions")
    op.drop_index("ix_lessons_course_id", table_name="lessons")
    op.drop_index("ix_attempts_user_created", table_name="attempts")
    op.create_index("ix_attempts_user_id", "attempts", ["user_id"])
