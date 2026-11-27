"""Persist generated module descriptions and curriculum ordering."""
from alembic import op
import sqlalchemy as sa

revision = "0002_lesson_ordering"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("lessons", sa.Column("module_description", sa.Text(), nullable=False, server_default=""))
    op.add_column("lessons", sa.Column("module_order", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("lessons", sa.Column("lesson_order", sa.Integer(), nullable=False, server_default="0"))
    # Earlier rows have no saved outline order. Use stable titles as the best
    # available one-time backfill; newly generated courses store true outline order.
    op.execute("""
        WITH modules AS (
            SELECT DISTINCT course_id, module_title FROM lessons
        ), ranked_modules AS (
            SELECT course_id, module_title,
                   ROW_NUMBER() OVER (PARTITION BY course_id ORDER BY module_title) - 1 AS module_order
            FROM modules
        )
        UPDATE lessons AS lesson
        SET module_order = ranked_modules.module_order
        FROM ranked_modules
        WHERE lesson.course_id = ranked_modules.course_id
          AND lesson.module_title = ranked_modules.module_title
    """)
    op.execute("""
        WITH ranked_lessons AS (
            SELECT id,
                   ROW_NUMBER() OVER (
                       PARTITION BY course_id, module_title ORDER BY lesson_title, objective
                   ) - 1 AS lesson_order
            FROM lessons
        )
        UPDATE lessons AS lesson
        SET lesson_order = ranked_lessons.lesson_order
        FROM ranked_lessons
        WHERE lesson.id = ranked_lessons.id
    """)


def downgrade():
    op.drop_column("lessons", "lesson_order")
    op.drop_column("lessons", "module_order")
    op.drop_column("lessons", "module_description")
