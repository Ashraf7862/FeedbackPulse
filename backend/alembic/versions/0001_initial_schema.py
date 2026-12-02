"""Initial Product Manager database schema.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-11-30 20:45:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0001_initial_schema"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("hashed_password", sa.String(length=255), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)
    op.create_index("ix_users_id", "users", ["id"], unique=False)

    op.create_table(
        "products",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("owner_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("product_type", sa.String(length=40), nullable=False),
        sa.Column("product_url", sa.String(length=500), nullable=True),
        sa.Column("keywords", sa.JSON(), nullable=False),
        sa.Column("integration_token_hash", sa.String(length=64), nullable=False),
        sa.Column("integration_token_encrypted", sa.Text(), nullable=False),
        sa.Column("integration_token_prefix", sa.String(length=20), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_products_id", "products", ["id"], unique=False)
    op.create_index("ix_products_owner_id", "products", ["owner_id"], unique=False)
    op.create_index(
        "ix_products_integration_token_hash",
        "products",
        ["integration_token_hash"],
        unique=True,
    )

    op.create_table(
        "feedback",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("external_id", sa.String(length=255), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("source_url", sa.String(length=1000), nullable=True),
        sa.Column("author_name", sa.String(length=150), nullable=True),
        sa.Column("author_handle", sa.String(length=150), nullable=True),
        sa.Column("original_created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "collected_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("analysis_status", sa.String(length=32), nullable=False),
        sa.Column("analysis_error", sa.Text(), nullable=True),
        sa.Column("analysis_attempts", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_feedback_analysis_status", "feedback", ["analysis_status"], unique=False)
    op.create_index("ix_feedback_collected_at", "feedback", ["collected_at"], unique=False)
    op.create_index("ix_feedback_content_hash", "feedback", ["content_hash"], unique=False)
    op.create_index("ix_feedback_id", "feedback", ["id"], unique=False)
    op.create_index("ix_feedback_product_id", "feedback", ["product_id"], unique=False)
    op.create_index(
        "ix_feedback_product_collected",
        "feedback",
        ["product_id", "collected_at"],
        unique=False,
    )
    op.create_index("ix_feedback_source", "feedback", ["source"], unique=False)
    op.create_index(
        "uq_feedback_product_source_external_id",
        "feedback",
        ["product_id", "source", "external_id"],
        unique=True,
        postgresql_where=sa.text("external_id IS NOT NULL"),
    )

    op.create_table(
        "feedback_analysis",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("feedback_id", sa.Integer(), nullable=False),
        sa.Column("sentiment", sa.String(length=32), nullable=False),
        sa.Column("category", sa.String(length=40), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column(
            "analyzed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("model_name", sa.String(length=100), nullable=False),
        sa.ForeignKeyConstraint(["feedback_id"], ["feedback.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_feedback_analysis_category", "feedback_analysis", ["category"], unique=False)
    op.create_index("ix_feedback_analysis_feedback_id", "feedback_analysis", ["feedback_id"], unique=True)
    op.create_index("ix_feedback_analysis_id", "feedback_analysis", ["id"], unique=False)
    op.create_index("ix_feedback_analysis_sentiment", "feedback_analysis", ["sentiment"], unique=False)

    op.create_table(
        "product_summaries",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=False),
        sa.Column("overall_sentiment", sa.String(length=32), nullable=True),
        sa.Column("summary_text", sa.Text(), nullable=False),
        sa.Column("common_complaints", sa.JSON(), nullable=False),
        sa.Column("requested_features", sa.JSON(), nullable=False),
        sa.Column("repeated_issues", sa.JSON(), nullable=False),
        sa.Column("positive_highlights", sa.JSON(), nullable=False),
        sa.Column("important_trends", sa.JSON(), nullable=False),
        sa.Column("feedback_count_snapshot", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("model_name", sa.String(length=100), nullable=True),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_product_summaries_id", "product_summaries", ["id"], unique=False)
    op.create_index("ix_product_summaries_product_id", "product_summaries", ["product_id"], unique=True)

    op.create_table(
        "platform_integrations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("platform_name", sa.String(length=50), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("status_detail", sa.Text(), nullable=True),
        sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_successful_collection", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("total_collected", sa.Integer(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_platform_integrations_id", "platform_integrations", ["id"], unique=False)
    op.create_index(
        "ix_platform_integrations_platform_name",
        "platform_integrations",
        ["platform_name"],
        unique=True,
    )

    op.create_table(
        "collection_logs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("platform_name", sa.String(length=50), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("collected_count", sa.Integer(), nullable=False),
        sa.Column("skipped_duplicates", sa.Integer(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_collection_logs_id", "collection_logs", ["id"], unique=False)
    op.create_index("ix_collection_logs_platform_name", "collection_logs", ["platform_name"], unique=False)
    op.create_index("ix_collection_logs_product_id", "collection_logs", ["product_id"], unique=False)

    op.create_table(
        "revoked_tokens",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("jti", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "revoked_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_revoked_tokens_jti", "revoked_tokens", ["jti"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_revoked_tokens_jti", table_name="revoked_tokens")
    op.drop_table("revoked_tokens")
    op.drop_index("ix_collection_logs_product_id", table_name="collection_logs")
    op.drop_index("ix_collection_logs_platform_name", table_name="collection_logs")
    op.drop_index("ix_collection_logs_id", table_name="collection_logs")
    op.drop_table("collection_logs")
    op.drop_index("ix_platform_integrations_platform_name", table_name="platform_integrations")
    op.drop_index("ix_platform_integrations_id", table_name="platform_integrations")
    op.drop_table("platform_integrations")
    op.drop_index("ix_product_summaries_product_id", table_name="product_summaries")
    op.drop_index("ix_product_summaries_id", table_name="product_summaries")
    op.drop_table("product_summaries")
    op.drop_index("ix_feedback_analysis_sentiment", table_name="feedback_analysis")
    op.drop_index("ix_feedback_analysis_id", table_name="feedback_analysis")
    op.drop_index("ix_feedback_analysis_feedback_id", table_name="feedback_analysis")
    op.drop_index("ix_feedback_analysis_category", table_name="feedback_analysis")
    op.drop_table("feedback_analysis")
    op.drop_index("uq_feedback_product_source_external_id", table_name="feedback")
    op.drop_index("ix_feedback_source", table_name="feedback")
    op.drop_index("ix_feedback_product_collected", table_name="feedback")
    op.drop_index("ix_feedback_product_id", table_name="feedback")
    op.drop_index("ix_feedback_id", table_name="feedback")
    op.drop_index("ix_feedback_content_hash", table_name="feedback")
    op.drop_index("ix_feedback_collected_at", table_name="feedback")
    op.drop_index("ix_feedback_analysis_status", table_name="feedback")
    op.drop_table("feedback")
    op.drop_index("ix_products_integration_token_hash", table_name="products")
    op.drop_index("ix_products_owner_id", table_name="products")
    op.drop_index("ix_products_id", table_name="products")
    op.drop_table("products")
    op.drop_index("ix_users_id", table_name="users")
    op.drop_index("ix_users_email", table_name="users")
    op.drop_table("users")

