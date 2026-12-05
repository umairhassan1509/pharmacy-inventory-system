import os
import re
import sqlite3
from pathlib import Path
import click
from .extensions import db, password_hasher
from .models import Settings, User


def create_administrator(email, name, password):
    email = email.strip().lower()
    if (
        not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email)
        or len(email) > 254
        or not 1 <= len(name.strip()) <= 100
    ):
        raise click.ClickException("Enter a valid email and name.")
    if not 12 <= len(password) <= 128:
        raise click.ClickException("Password must contain 12 to 128 characters.")
    db.session.get(Settings, 1, with_for_update=True)
    if db.session.scalar(db.select(User.id).where(User.role == "admin", User.active.is_(True)).limit(1)) is not None:
        raise click.ClickException("An active administrator already exists.")
    if db.session.scalar(db.select(User).where(User.email == email)):
        raise click.ClickException("An account with this email already exists.")
    db.session.add(
        User(
            name=name.strip(),
            email=email,
            password_hash=password_hasher.hash(password),
            role="admin",
        )
    )
    db.session.commit()


def register_commands(app):
    @app.cli.command("create-admin")
    @click.option("--email", prompt=True)
    @click.option("--name", prompt=True)
    @click.password_option()
    def create_admin(email, name, password):
        """Create an administrator without embedding credentials in source."""
        create_administrator(email, name, password)
        click.echo("Administrator created.")

    @app.cli.command("bootstrap-admin")
    @click.pass_context
    def bootstrap_admin(context):
        """Initialize an empty installation from private deployment variables."""
        if db.session.scalar(db.select(User.id).limit(1)) is not None:
            click.echo("Installation already has accounts. Bootstrap skipped.")
            return
        email = os.getenv("INITIAL_ADMIN_EMAIL", "")
        password = os.getenv("INITIAL_ADMIN_PASSWORD", "")
        name = os.getenv("INITIAL_ADMIN_NAME", "Administrator")
        if not email or not password:
            raise click.ClickException(
                "Set INITIAL_ADMIN_EMAIL and INITIAL_ADMIN_PASSWORD for the first deployment."
            )
        context.invoke(create_admin, email=email, name=name, password=password)

    @app.cli.command("backup-sqlite")
    @click.argument("destination", type=click.Path())
    def backup_sqlite(destination):
        """Create a consistent local SQLite backup using its online backup API."""
        if db.engine.dialect.name != "sqlite":
            raise click.ClickException("Use mysqldump for MySQL. See README.")
        path = Path(destination)
        if path.exists():
            raise click.ClickException("Destination already exists.")
        with sqlite3.connect(db.engine.url.database) as source, sqlite3.connect(
            path
        ) as target:
            source.backup(target)
        click.echo("Backup created.")
