"""Explicit one-time Cloud SQL provisioning job. Never called by the API."""

import os

import psycopg
from psycopg import sql
from sqlalchemy.engine import make_url


def provision() -> None:
    admin = make_url(os.environ["ADMIN_DATABASE_URL"])
    runtime = make_url(os.environ["RUNTIME_DATABASE_URL"])
    migration = make_url(os.environ["MIGRATION_DATABASE_URL"])
    with psycopg.connect(
        host=admin.query["host"],
        dbname=admin.database,
        user=admin.username,
        password=admin.password,
        autocommit=True,
    ) as connection:
        connection.execute("CREATE EXTENSION IF NOT EXISTS postgis")
        for account in (runtime, migration):
            exists = connection.execute(
                "SELECT 1 FROM pg_roles WHERE rolname = %s", (account.username,)
            ).fetchone()
            if not exists:
                connection.execute(
                    sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                        sql.Identifier(account.username), sql.Literal(account.password)
                    )
                )
            connection.execute(
                sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                    sql.Identifier(admin.database), sql.Identifier(account.username)
                )
            )
        connection.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
        connection.execute(
            sql.SQL("GRANT USAGE, CREATE ON SCHEMA public TO {}").format(
                sql.Identifier(migration.username)
            )
        )
        connection.execute(
            sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(runtime.username))
        )
    # Cloud SQL's postgres user cannot change another role's default privileges.
    # Configure object grants while connected as the schema-creating identity.
    with psycopg.connect(
        host=admin.query["host"],
        dbname=admin.database,
        user=migration.username,
        password=migration.password,
        autocommit=True,
    ) as connection:
        connection.execute(
            sql.SQL(
                "ALTER DEFAULT PRIVILEGES FOR ROLE {} IN SCHEMA public "
                "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {}"
            ).format(sql.Identifier(migration.username), sql.Identifier(runtime.username))
        )
        connection.execute(
            sql.SQL(
                "ALTER DEFAULT PRIVILEGES FOR ROLE {} IN SCHEMA public "
                "GRANT USAGE, SELECT ON SEQUENCES TO {}"
            ).format(sql.Identifier(migration.username), sql.Identifier(runtime.username))
        )
        # Also cover objects created by a migration before provisioning was retried.
        for (table,) in connection.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tableowner = current_user"
        ).fetchall():
            connection.execute(
                sql.SQL("GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE {} TO {}").format(
                    sql.Identifier("public", table), sql.Identifier(runtime.username)
                )
            )
        connection.execute(
            sql.SQL("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {}").format(
                sql.Identifier(runtime.username)
            )
        )
    print("PostGIS and separate migration/runtime roles provisioned.")


if __name__ == "__main__":
    provision()
