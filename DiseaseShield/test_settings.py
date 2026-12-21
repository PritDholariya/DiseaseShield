"""Exercise settings in isolation without accessing the developer's .env."""

import os
import runpy
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from django.core.exceptions import ImproperlyConfigured


class SettingsTests(unittest.TestCase):
    database = dict(DB_NAME="sample", DB_USER="tester", DB_PASSWORD="synthetic",
                    DB_HOST="localhost", DB_PORT="3306")

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.env_file = root / ".env"
        self.settings = root / "DiseaseShield" / "settings.py"
        self.settings.parent.mkdir()
        shutil.copyfile(Path(__file__).with_name("settings.py"), self.settings)

    def load_settings(self, environment):
        with patch.dict(os.environ, environment, clear=True):
            return runpy.run_path(str(self.settings))

    def load_key(self, **environment):
        return self.load_settings({"DJANGO_ENV": "development", **self.database, **environment})["SECRET_KEY"]

    def load_db(self, environment):
        return self.load_settings({
            "DJANGO_SECRET_KEY": "test-value", "DJANGO_ENV": "development", **environment
        })["DATABASES"]["default"]

    def web(self, **environment):
        return self.load_settings({"DJANGO_SECRET_KEY": "test-value", **self.database, **environment})

    def test_production_defaults(self):
        config = self.web(DJANGO_ALLOWED_HOSTS=" App.Example.org, api.example.org ")
        self.assertIs(config["DEBUG"], False)
        for setting in ("SESSION_COOKIE_SECURE", "CSRF_COOKIE_SECURE", "SECURE_SSL_REDIRECT"):
            self.assertIs(config[setting], True)
        self.assertEqual(config["ALLOWED_HOSTS"], ["app.example.org", "api.example.org"])
        with self.assertRaisesRegex(ImproperlyConfigured, "DJANGO_ALLOWED_HOSTS"):
            self.web()

    def test_invalid_hosts(self):
        for hosts in ("", "*", ".example.org", "https://example.org", "example.org:443",
                      "example.org,", "a,,b", "bad host", "[invalid]", "example.org/path"):
            with self.subTest(hosts=hosts), self.assertRaisesRegex(ImproperlyConfigured, "DJANGO_ALLOWED_HOSTS"):
                self.web(DJANGO_ALLOWED_HOSTS=hosts)

    def test_cors_defaults_and_overrides(self):
        production = {"DJANGO_ALLOWED_HOSTS": "api.example.org"}
        config = self.web(**production)
        self.assertEqual(config["CORS_ALLOWED_ORIGINS"], [])
        self.assertFalse(config["CORS_ALLOW_ALL_ORIGINS"])
        self.assertFalse(config["CORS_ALLOW_CREDENTIALS"])
        self.assertEqual(self.web(DJANGO_ENV="development")["CORS_ALLOWED_ORIGINS"],
                         ["http://localhost:3000", "http://localhost:5173"])
        self.env_file.write_text("CORS_ALLOWED_ORIGINS=https://app.example.org\n", encoding="utf-8")
        self.assertEqual(self.web(**production)["CORS_ALLOWED_ORIGINS"], ["https://app.example.org"])
        self.assertEqual(self.web(**production, CORS_ALLOWED_ORIGINS="")["CORS_ALLOWED_ORIGINS"], [])
        origins = "https://one.example.org, https://two.example.org:8443"
        self.assertEqual(self.web(**production, CORS_ALLOWED_ORIGINS=origins)["CORS_ALLOWED_ORIGINS"],
                         origins.split(", "))

    def test_invalid_cors_configuration(self):
        for origin in ("*", "null", "http://localhost:5173", "https://*.example.org",
                       "https://example.org/", "https://example.org:65536", "https://example.org:0",
                       "https://user@example.org", "https://example.org?x", "https://example.org,"):
            with self.subTest(origin=origin), self.assertRaisesRegex(ImproperlyConfigured, "CORS_ALLOWED_ORIGINS"):
                self.web(DJANGO_ALLOWED_HOSTS="api.example.org", CORS_ALLOWED_ORIGINS=origin)

    def test_mode_and_debug_validation(self):
        for mode in ("", "developmnt", "staging"):
            with self.assertRaisesRegex(ImproperlyConfigured, "DJANGO_ENV"):
                self.web(DJANGO_ENV=mode)
        for flag in ("", "yes", "true", "1"):
            with self.assertRaisesRegex(ImproperlyConfigured, "DJANGO_DEBUG"):
                self.web(DJANGO_ENV="production", DJANGO_DEBUG=flag, DJANGO_ALLOWED_HOSTS="example.org")

    def test_development_defaults_and_overrides(self):
        config = self.web(DJANGO_ENV="development")
        for setting in ("SESSION_COOKIE_SECURE", "CSRF_COOKIE_SECURE", "SECURE_SSL_REDIRECT"):
            self.assertIs(config[setting], False)
        self.assertEqual(config["ALLOWED_HOSTS"], ["localhost", "127.0.0.1", "[::1]"])
        self.assertIs(config["DEBUG"], False)
        self.env_file.write_text("DJANGO_ENV=development\nDJANGO_DEBUG=true\n", encoding="utf-8")
        self.assertIs(self.web()["DEBUG"], True)
        with self.assertRaisesRegex(ImproperlyConfigured, "DJANGO_DEBUG"):
            self.web(DJANGO_ENV="production")
        for flag in ("0", "False"):
            config = self.web(DJANGO_ENV="production", DJANGO_DEBUG=flag, DJANGO_ALLOWED_HOSTS="[::1]")
            self.assertIs(config["DEBUG"], False)
            self.assertEqual(config["ALLOWED_HOSTS"], ["[::1]"])

    def test_mysql_mapping(self):
        db = self.load_db(self.database)
        self.assertEqual(db["ENGINE"], "django.db.backends.mysql")
        for name, value in self.database.items():
            self.assertEqual(db[name.removeprefix("DB_")], value)

    def test_mysql_file_and_partial_override(self):
        values = self.database | {"DB_PASSWORD": "literal${DB_NAME}#value"}
        self.env_file.write_text("".join(f"{k}='{v}'\n" for k, v in values.items()), encoding="utf-8")
        db = self.load_db({"DB_NAME": "override"})
        self.assertEqual(db["NAME"], "override")
        self.assertEqual(db["PASSWORD"], values["DB_PASSWORD"])
        with self.assertRaisesRegex(ImproperlyConfigured, "DB_USER"):
            self.load_db({"DB_USER": ""})

    def test_missing_and_blank_mysql_fields(self):
        for name in self.database:
            for value in (None, "", "  "):
                with self.subTest(field=name, value=value):
                    env = self.database.copy()
                    if value is None:
                        del env[name]
                    else:
                        env[name] = value
                    with self.assertRaisesRegex(ImproperlyConfigured, name):
                        self.load_db(env)

    def test_port_validation(self):
        for port in ("1", "65535"):
            self.assertEqual(self.load_db(self.database | {"DB_PORT": port})["PORT"], port)
        for port in ("0", "65536", "-1", "3.5", "invalid-port"):
            with self.assertRaisesRegex(ImproperlyConfigured, "DB_PORT") as error:
                self.load_db(self.database | {"DB_PORT": port})
            self.assertNotIn("invalid-port", str(error.exception))

    def test_legacy_empty_password_requires_local_debug(self):
        env = self.database | {"DB_ALLOW_EMPTY_PASSWORD": "1", "DB_PASSWORD": "", "DJANGO_DEBUG": "1"}
        self.assertEqual(self.load_db(env)["PASSWORD"], "")
        for change in ({"DB_HOST": "db.example.org"}, {"DB_PASSWORD": "  "}):
            with self.assertRaisesRegex(ImproperlyConfigured, "DB_PASSWORD"):
                self.load_db(env | change)
        with self.assertRaisesRegex(ImproperlyConfigured, "DB_PASSWORD"):
            self.load_db({k: v for k, v in env.items() if k != "DB_PASSWORD"})
        for mode in ("production", "development"):
            with self.assertRaisesRegex(ImproperlyConfigured, "DB_PASSWORD"):
                self.web(**(env | {"DJANGO_ENV": mode, "DJANGO_DEBUG": "false",
                                   "DJANGO_ALLOWED_HOSTS": "example.org"}))

    def test_environment_only(self):
        self.assertTrue(self.load_key(DJANGO_SECRET_KEY="test-value") == "test-value")

    def test_file_and_environment_precedence(self):
        self.env_file.write_text("DJANGO_SECRET_KEY=from-file\n", encoding="utf-8")
        self.assertTrue(self.load_key() == "from-file")
        self.assertTrue(self.load_key(DJANGO_SECRET_KEY="override") == "override")
        with self.assertRaisesRegex(ImproperlyConfigured, "DJANGO_SECRET_KEY"):
            self.load_key(DJANGO_SECRET_KEY="")

    def test_missing_or_blank_key(self):
        for environment in ({}, {"DJANGO_SECRET_KEY": "  "}):
            with self.assertRaisesRegex(ImproperlyConfigured, "DJANGO_SECRET_KEY"):
                self.load_key(**environment)
        self.env_file.write_text("DJANGO_SECRET_KEY=\n", encoding="utf-8")
        with self.assertRaisesRegex(ImproperlyConfigured, "DJANGO_SECRET_KEY"):
            self.load_key()
