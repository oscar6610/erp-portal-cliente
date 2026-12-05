"""Defensive production-settings tests; no remote connections or real credentials."""
import os
import ssl
import subprocess
import sys
import tempfile
import unittest
from importlib import resources
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
PYTHON = sys.executable


class ProductionSettingsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._temporary_ca = None
        try:
            candidate = resources.files("certifi").joinpath("cacert.pem")
            if candidate.is_file():
                cls.ca = Path(candidate)
                return
        except (ModuleNotFoundError, FileNotFoundError, OSError):
            pass

        from datetime import datetime, timezone
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.x509.oid import NameOID

        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "synthetic test CA")])
        now = datetime.now(timezone.utc)
        certificate = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now).not_valid_after(now.replace(year=2036))
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .sign(key, hashes.SHA256()))
        temporary = tempfile.NamedTemporaryFile(mode="wb", suffix=".pem", delete=False)
        temporary.write(certificate.public_bytes(serialization.Encoding.PEM))
        temporary.close()
        cls._temporary_ca = Path(temporary.name)
        cls.ca = cls._temporary_ca

    @classmethod
    def tearDownClass(cls):
        if cls._temporary_ca is not None:
            cls._temporary_ca.unlink(missing_ok=True)

    def _env(self, overrides=None):
        env = os.environ.copy()
        env.update(
            {
                "DJANGO_SETTINGS_MODULE": "config.settings_production",
                "DJANGO_SECRET_KEY": "synthetic-production-key-abcdefghijklmnopqrstuvwxyz-0123456789",
                "DJANGO_DEBUG": "0",
                "DJANGO_ALLOWED_HOSTS": "portal.example.test",
                "DJANGO_CSRF_TRUSTED_ORIGINS": "https://portal.example.test",
                "DB_ENGINE": "mysql",
                "DB_NAME": "synthetic_db",
                "DB_USER": "synthetic_user",
                "DB_PASSWORD": "synthetic-password-only",
                "DB_HOST": "mysql.example.test",
                "DB_PORT": "3306",
                "DB_SSL_CA": str(self.ca),
                "DB_SSL_SERVER_IDENTITY": "mysql.example.test",
                "DB_SSL_VERIFY_IDENTITY": "1",
            }
        )
        env.update(overrides or {})
        return env

    def _run(self, overrides=None, code="import django; django.setup()"):
        return subprocess.run(
            [PYTHON, "-c", code],
            cwd=ROOT,
            env=self._env(overrides),
            capture_output=True,
            text=True,
        )

    def assert_rejected(self, overrides, reason):
        result = self._run(overrides)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(reason, result.stderr)

    def test_synthetic_configuration_is_valid_without_connection(self):
        result = self._run(
            code=(
                "import django, ssl; django.setup(); "
                "from django.conf import settings; "
                "o=settings.DATABASES['default']['OPTIONS']['ssl']; "
                "assert o['check_hostname'] is True; assert o['verify_mode'] == ssl.CERT_REQUIRED"
            )
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_missing_process_secret_is_not_filled_by_dotenv(self):
        result = self._run(
            {"DJANGO_SECRET_KEY": ""},
            "import dotenv; dotenv.load_dotenv=lambda *a, **k: (_ for _ in ()).throw(AssertionError('dotenv called')); import config.settings_production",
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Production requires DJANGO_SECRET_KEY", result.stderr)
        self.assertNotIn("dotenv called", result.stderr)

    def test_production_import_requires_exact_settings_module_before_base_import(self):
        result = self._run({"DJANGO_SETTINGS_MODULE": ""}, "import config.settings_production")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("DJANGO_SETTINGS_MODULE=config.settings_production", result.stderr)

    def test_secret_policy_rejects_short_low_diversity_and_django_prefix(self):
        self.assert_rejected({"DJANGO_SECRET_KEY": "short"}, "at least 50 characters")
        self.assert_rejected({"DJANGO_SECRET_KEY": "a" * 60}, "5 distinct characters")
        self.assert_rejected({"DJANGO_SECRET_KEY": "django-insecure-" + "A" * 60}, "insecure/example prefix")

    def test_required_credentials_and_sqlite_fail_with_reasons(self):
        self.assert_rejected({"DB_PASSWORD": ""}, "Production requires DB_PASSWORD")
        self.assert_rejected({"DB_ENGINE": "sqlite"}, "DB_ENGINE=mysql")

    def test_port_must_be_in_range(self):
        self.assert_rejected({"DB_PORT": "0"}, "between 1 and 65535")
        self.assert_rejected({"DB_PORT": "65536"}, "between 1 and 65535")
        self.assert_rejected({"DB_PORT": "not-a-port"}, "must be numeric")
        self.assert_rejected({"DB_PORT": "１２３"}, "must be numeric")
        self.assert_rejected({"DB_PORT": " 3306"}, "must be numeric")

    def test_web_and_database_hosts_must_be_explicit_dns_or_ip(self):
        self.assert_rejected({"DJANGO_ALLOWED_HOSTS": "https://portal.example.test"}, "DJANGO_ALLOWED_HOSTS")
        self.assert_rejected({"DJANGO_ALLOWED_HOSTS": "portal.example.test/path"}, "DJANGO_ALLOWED_HOSTS")
        self.assert_rejected({"DB_HOST": "mysql.example.test/socket"}, "DB_HOST")
        self.assert_rejected({"DB_SSL_SERVER_IDENTITY": "other.example.test"}, "must match DB_HOST")

    def test_origin_must_be_canonical_https_without_extra_components(self):
        for origin in (
            "http://portal.example.test",
            "https://portal.example.test/",
            "https://user@portal.example.test",
            "https://portal.example.test/path",
            "https://portal.example.test?x=1",
            "https://portal.example.test#fragment",
            "https://portal.example.test?",
            "https://portal.example.test#",
            "https://portal.example.test:",
            "https://portal.example.test:0443",
            "https://[::1]/",
        ):
            self.assert_rejected({"DJANGO_CSRF_TRUSTED_ORIGINS": origin}, "canonical HTTPS origins")

    def test_ca_must_be_a_real_parseable_bundle(self):
        self.assert_rejected({"DB_SSL_CA": str(ROOT / "missing-ca.pem")}, "existing CA file")
        self.assert_rejected({"DB_SSL_CA": str(ROOT / ".env.example")}, "valid CA certificate bundle")


if __name__ == "__main__":
    unittest.main()
