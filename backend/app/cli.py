"""Command line interface commands for NaijaNews."""

from __future__ import annotations

import click
from flask import Flask

from app.admin_cli import register_admin_cli
from app.ingestion.pipeline import run_pipeline
from app.ingestion.retention import prune_expired_data
from app.services.seed import seed_all
from app.services.story_maintenance import reconcile_leads


def register_cli(app: Flask) -> None:
    """Register custom CLI commands with the Flask application."""
    register_admin_cli(app)

    @app.cli.group("stories")
    def stories_group() -> None:
        """Bounded story maintenance."""

    @stories_group.command("reconcile-leads")
    @click.option("--after-id", type=click.IntRange(min=0), default=0)
    @click.option("--limit", type=click.IntRange(min=1, max=100), default=100)
    def reconcile_leads_command(after_id: int, limit: int) -> None:
        """Repair one page of legacy leads; continue with next_after_id if present."""
        result = reconcile_leads(after_id=after_id, limit=limit)
        click.echo(
            f"Examined: {result.examined}; changed: {result.changed}; "
            f"next_after_id: {result.next_after_id}"
        )

    @app.cli.command("seed")
    @click.option(
        "--dry-run",
        is_flag=True,
        default=False,
        help="Simulate the seed run without committing changes.",
    )
    def seed_command(dry_run: bool) -> None:
        """Seed launch publishers, categories, and tags."""
        click.echo(f"Seeding database{' (dry run)' if dry_run else ''}...")
        results = seed_all(dry_run=dry_run)
        for entity, count in results.items():
            click.echo(f"  - {entity}: {count} inserted")
        if dry_run:
            click.echo("Dry run complete. No changes were committed.")
        else:
            click.echo("Seeding complete.")

    @app.cli.group("feeds")
    def feeds_group() -> None:
        """Feed management and execution commands."""

    @feeds_group.command("fetch")
    @click.argument("feed_id", type=int)
    def fetch_feed_command(feed_id: int) -> None:
        """Run ingestion synchronously for a single feed."""
        click.echo(f"Fetching feed {feed_id}...")
        result = run_pipeline(feed_id)
        click.echo(f"Status: {result.status}")
        click.echo(f"  - items seen: {result.items_seen}")
        click.echo(f"  - items new: {result.items_new}")
        click.echo(f"  - items duplicate: {result.items_duplicate}")
        click.echo(f"  - items rejected: {result.items_rejected}")
        click.echo(f"  - items failed: {result.items_failed}")
        if result.error:
            click.echo(f"  - error: {result.error}")

    @feeds_group.command("status")
    def feeds_status_command() -> None:
        """Summarise feed health, active counts, and recent failures."""
        from app.services.publishers import get_feed_status_summary

        summary = get_feed_status_summary()

        click.echo("=== Feed Status Overview ===")
        click.echo(f"Total Feeds:    {summary.total_feeds}")
        click.echo(f"Active Feeds:   {summary.active_feeds}")
        click.echo(f"Approved Feeds: {summary.approved_feeds}")
        rate_str = f"{summary.success_rate_24h:.1f}%"
        click.echo(f"24h Runs:       {summary.total_runs_24h} (Success Rate: {rate_str})")

        if summary.failing_feeds:
            click.echo("\n--- Failing / Inactive Feeds ---")
            for f in summary.failing_feeds:
                status_str = "ACTIVE" if f.is_active else "DISABLED"
                click.echo(
                    f"  Feed #{f.feed_id} [{status_str}] ({f.publisher_name}): "
                    f"{f.consecutive_failures} failures | Error: {f.last_error or 'None'}"
                )
        else:
            click.echo("\nAll feeds are healthy with 0 consecutive failures.")

    @app.cli.group("retention")
    def retention_group() -> None:
        """Data retention management commands."""

    @retention_group.command("run")
    @click.option(
        "--dry-run",
        is_flag=True,
        default=False,
        help="Simulate the retention pruning run without committing changes.",
    )
    def retention_run_command(dry_run: bool) -> None:
        """Prune expired articles (>180d), orphaned clusters, and old logs (>30d)."""
        click.echo(f"Running data retention pruning{' (dry run)' if dry_run else ''}...")
        result = prune_expired_data(dry_run=dry_run)
        click.echo(f"  - articles pruned: {result.articles_pruned}")
        click.echo(f"  - orphaned clusters pruned: {result.clusters_pruned}")
        click.echo(f"  - orphaned images pruned: {result.images_pruned}")
        click.echo(f"  - fetch runs pruned: {result.fetch_runs_pruned}")
        click.echo(f"  - rejected items pruned: {result.rejected_items_pruned}")
        if dry_run:
            click.echo("Dry run complete. No rows were deleted.")
        else:
            click.echo("Retention pruning complete.")
