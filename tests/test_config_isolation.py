"""External integrations stay off during tests even when .env or *_FILE sets them (#34)."""

import json
import os
import subprocess
import sys
from pathlib import Path

from pam import config, jev, web, web_alerts

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_external_integrations_are_off_by_default():
    assert config.SLACK_BOT_TOKEN is None
    assert config.SLACK_APP_TOKEN is None
    assert config.SLACK_ALLOWED_USERS == set()
    assert config.SLACK_NOTIFY_USER is None
    assert config.JEV_MODE == "off"
    assert config.TYPESAFE_API_KEY is None
    assert not jev.enabled()
    assert config.SEARXNG_URL == ""
    assert not web.enabled()
    assert not config.WEB_ALERTS
    assert not web_alerts.enabled()


def _import_config_with_env_files(tmp_path: Path, env_text: str) -> dict:
    """Import tests.conftest then pam.config in a fresh Python process rooted at tmp_path."""
    (tmp_path / ".env").write_text(env_text, encoding="utf-8")
    cfg_dir = tmp_path / "pam_config"
    cfg_dir.mkdir(exist_ok=True)
    (cfg_dir / "pam.env").write_text(env_text, encoding="utf-8")

    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("PAM_")
    }
    env["PAM_CONFIG_DIR"] = str(cfg_dir)
    env["PYTHONPATH"] = str(REPO_ROOT)

    probe = (
        "import json; "
        "import tests.conftest; "
        "from pam import config, jev, web, web_alerts; "
        "print(json.dumps({"
        "'slack_bot': config.SLACK_BOT_TOKEN, "
        "'slack_app': config.SLACK_APP_TOKEN, "
        "'slack_users': sorted(config.SLACK_ALLOWED_USERS), "
        "'slack_notify': config.SLACK_NOTIFY_USER, "
        "'jev_mode': config.JEV_MODE, "
        "'typesafe_key': config.TYPESAFE_API_KEY, "
        "'jev_enabled': jev.enabled(), "
        "'searxng_url': config.SEARXNG_URL, "
        "'web_enabled': web.enabled(), "
        "'web_alerts': config.WEB_ALERTS, "
        "'web_alerts_enabled': web_alerts.enabled()"
        "}))"
    )
    proc = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(proc.stdout)


def test_conftest_overrides_dotenv_direct_values(tmp_path):
    dotenv = "\n".join([
        "PAM_SLACK_BOT_TOKEN=xoxb-real-token",
        "PAM_SLACK_APP_TOKEN=xapp-real-token",
        "PAM_SLACK_ALLOWED_USERS=U12345,U67890",
        "PAM_SLACK_NOTIFY_USER=U12345",
        "PAM_JEV=gate",
        "PAM_TYPESAFE_API_KEY=ts-real-key",
        "PAM_SEARXNG_URL=http://127.0.0.1:8888",
        "PAM_WEB_ALERTS=1",
    ])
    state = _import_config_with_env_files(tmp_path, dotenv)
    assert state == {
        "slack_bot": None,
        "slack_app": None,
        "slack_users": [],
        "slack_notify": None,
        "jev_mode": "off",
        "typesafe_key": None,
        "jev_enabled": False,
        "searxng_url": "",
        "web_enabled": False,
        "web_alerts": False,
        "web_alerts_enabled": False,
    }


def test_conftest_overrides_dotenv_secret_file_settings(tmp_path):
    secret_file = tmp_path / "secret.txt"
    secret_file.write_text("real-secret-from-file\n", encoding="utf-8")
    secret_path = secret_file.as_posix()
    dotenv = "\n".join([
        f"PAM_SLACK_BOT_TOKEN_FILE={secret_path}",
        f"PAM_SLACK_APP_TOKEN_FILE={secret_path}",
        "PAM_JEV=replace",
        f"PAM_TYPESAFE_API_KEY_FILE={secret_path}",
    ])
    state = _import_config_with_env_files(tmp_path, dotenv)
    assert state["slack_bot"] is None
    assert state["slack_app"] is None
    assert state["jev_mode"] == "off"
    assert state["typesafe_key"] is None
    assert state["jev_enabled"] is False
