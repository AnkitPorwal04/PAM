"""Integration tests use a separate `pam_test` database so your real memory is untouched.

They need Postgres (with pgvector) and Ollama running, like the app itself.
"""

import os

import psycopg
import pytest

TEST_DB = os.getenv("PAM_TEST_DATABASE_URL", "postgresql://localhost:5432/pam_test")
os.environ["PAM_DATABASE_URL"] = TEST_DB  # must happen before pam.config is imported
os.environ["PAM_API_TOKEN"] = "test-token"  # never touch the real token file
os.environ["PAM_ALLOWED_HOSTS"] = "127.0.0.1,localhost,testserver"  # TestClient's host
# Keep optional external integrations off regardless of ./.env or ~/.config/pam/pam.env;
# python-dotenv never overwrites an existing env var, even when set to "".
os.environ["PAM_SLACK_BOT_TOKEN"] = ""
os.environ["PAM_SLACK_BOT_TOKEN_FILE"] = ""
os.environ["PAM_SLACK_APP_TOKEN"] = ""
os.environ["PAM_SLACK_APP_TOKEN_FILE"] = ""
os.environ["PAM_SLACK_ALLOWED_USERS"] = ""
os.environ["PAM_SLACK_NOTIFY_USER"] = ""
os.environ["PAM_JEV"] = "off"
os.environ["PAM_TYPESAFE_API_KEY"] = ""
os.environ["PAM_TYPESAFE_API_KEY_FILE"] = ""
os.environ["PAM_SEARXNG_URL"] = ""
os.environ["PAM_WEB_ALERTS"] = "0"



@pytest.fixture(scope="session")
def db_conn():
    admin_url = TEST_DB.rsplit("/", 1)[0] + "/postgres"
    name = TEST_DB.rsplit("/", 1)[1]
    with psycopg.connect(admin_url, autocommit=True) as admin:
        admin.execute(f'DROP DATABASE IF EXISTS "{name}"')
        admin.execute(f'CREATE DATABASE "{name}"')
    from pam import migrate

    migrate.migrate(TEST_DB)

    from pam import db

    conn = db.connect()
    yield conn
    conn.close()


@pytest.fixture
def clean_db(db_conn):
    db_conn.execute("TRUNCATE events, suggestions, web_suggestions, tuning RESTART IDENTITY")
    return db_conn
