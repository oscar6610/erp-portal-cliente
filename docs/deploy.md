# Production deployment

Set DJANGO_SETTINGS_MODULE=config.settings_production and inject every value from .env.example through the process environment or a secret manager. Production has an explicit dotenv guard: it never loads .env, and a missing process variable cannot be filled from that file. The deployment path is not yet verified against a real provider.

The configuration fails closed before importing the base settings unless DJANGO_SETTINGS_MODULE is exactly config.settings_production. It requires DB_ENGINE=mysql, a process-supplied secret key of at least 50 characters with at least 5 distinct characters and no insecure Django/example prefix, explicit DNS/IP hosts, a fully canonical HTTPS origin (including bracketed IPv6 and an optional decimal port), and DB_PORT as ASCII decimal from 1 through 65535. Wildcards, URLs, empty delimiters and socket/path forms are rejected; the process environment is not mutated.

DB_SSL_CA must be an existing, parseable PEM CA bundle. DB_SSL_SERVER_IDENTITY must be a valid DNS name or IP and exactly match DB_HOST; the MySQL options use CA verification, ssl.CERT_REQUIRED, and hostname checking. No database connection is made by the configuration tests or settings import.

Run python manage.py check --deploy and migrations only from the network that can reach the planned TLS MySQL service. The repository does not perform deployment, create credentials, connect to a database, or assume a provider/proxy boundary.

The configuration forces HTTPS, secure cookies and one-year HSTS. DJANGO_SECURE_HSTS_PRELOAD remains disabled until every subdomain is verified to support HTTPS. SECURE_PROXY_SSL_HEADER is intentionally not configured; real deployment and proxy behavior remain pending and infrastructure must document and test any trusted TLS-terminating boundary before adding it.

The admin (/admin/) remains available. Restrict it to the confirmed administrative network, use individual strong-password accounts and review access. Production uses Django's dummy email backend until a real provider is separately configured and tested.
