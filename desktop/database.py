"""Run the bundled MySQL instance with a private, persistent data directory."""

import json
import logging
import secrets
import socket
import subprocess
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep

import pymysql
from sqlalchemy import URL


class LocalDatabase:
    def __init__(self, distribution, home):
        self.distribution = distribution
        self.home = home
        self.data = home / "mysql-data"
        self.credentials_path = home / "credentials.json"
        self.ready = home / "mysql-provisioned"
        self.server = distribution / "bin" / "mysqld.exe"
        self.process = None
        self.port = None
        self.credentials = self._load_credentials()

    def _load_credentials(self):
        if not self.credentials_path.exists():
            if self.data.exists():
                raise RuntimeError("Database credentials are missing. Restore them from backup.")
            credentials = {name: secrets.token_hex(32) for name in ("root", "app", "shutdown", "session")}
            temporary = self.credentials_path.with_suffix(".tmp")
            temporary.write_text(json.dumps(credentials), encoding="utf-8")
            temporary.replace(self.credentials_path)
        credentials = json.loads(self.credentials_path.read_text(encoding="utf-8"))
        for name in ("root", "app", "shutdown", "session"):
            value = credentials[name]
            if len(value) != 64 or any(char not in "0123456789abcdef" for char in value):
                raise RuntimeError("Invalid local database credentials.")
        return credentials

    def _initialize(self):
        if self.data.exists():
            return
        staging = self.home / "mysql-initializing"
        if staging.exists():
            import shutil
            shutil.rmtree(staging)
        subprocess.run(
            [str(self.server), "--no-defaults", "--initialize", f"--basedir={self.distribution}",
             f"--datadir={staging}", f"--log-error={self.home / 'mysql-initialize.log'}"],
            creationflags=subprocess.CREATE_NO_WINDOW, check=True, timeout=180,
        )
        staging.rename(self.data)
        (self.home / "mysql-initialize.log").unlink(missing_ok=True)

    def _provision_script(self, path):
        root = self.credentials["root"]
        app = self.credentials["app"]
        shutdown = self.credentials["shutdown"]
        path.write_text(
            f"ALTER USER 'root'@'localhost' IDENTIFIED BY '{root}';\n"
            "CREATE DATABASE IF NOT EXISTS pharmacy CHARACTER SET utf8mb4;\n"
            f"CREATE USER IF NOT EXISTS 'pharmacy_app'@'127.0.0.1' IDENTIFIED BY '{app}';\n"
            "GRANT ALL PRIVILEGES ON pharmacy.* TO 'pharmacy_app'@'127.0.0.1';\n"
            f"CREATE USER IF NOT EXISTS 'pharmacy_stop'@'127.0.0.1' IDENTIFIED BY '{shutdown}';\n"
            "GRANT SHUTDOWN ON *.* TO 'pharmacy_stop'@'127.0.0.1';\n",
            encoding="ascii",
        )

    def _connect(self, user, credential, database=None):
        return pymysql.connect(host="127.0.0.1", port=self.port, user=user,
                               password=self.credentials[credential], database=database,
                               connect_timeout=2, read_timeout=5, write_timeout=5)

    def __enter__(self):
        startup = self.home / "mysql-provision.sql"
        try:
            self._initialize()
            with socket.socket() as port_probe:
                port_probe.bind(("127.0.0.1", 0))
                self.port = port_probe.getsockname()[1]
            command = [
                str(self.server), "--no-defaults", f"--basedir={self.distribution}",
                f"--datadir={self.data}", "--bind-address=127.0.0.1",
                f"--port={self.port}", "--skip-name-resolve", "--mysqlx=OFF",
                "--innodb-buffer-pool-size=64M", "--max-connections=20",
                f"--log-error={self.home / 'mysql.log'}",
            ]
            if not self.ready.exists():
                self._provision_script(startup)
                command.append(f"--init-file={startup}")
            self.process = subprocess.Popen(
                command, creationflags=subprocess.CREATE_NO_WINDOW,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            deadline = monotonic() + 90
            while monotonic() < deadline:
                if self.process.poll() is not None:
                    raise RuntimeError("MySQL stopped during startup. Check mysql.log.")
                try:
                    with self._connect("pharmacy_app", "app", "pharmacy"):
                        pass
                    with self._connect("pharmacy_stop", "shutdown"):
                        pass
                except pymysql.MySQLError:
                    sleep(0.25)
                    continue
                self.ready.touch()
                return self
            raise RuntimeError("The local database did not become ready. Check mysql.log.")
        except BaseException:
            self.close()
            raise
        finally:
            startup.unlink(missing_ok=True)

    @property
    def url(self):
        return URL.create("mysql+pymysql", username="pharmacy_app",
                          password=self.credentials["app"], host="127.0.0.1",
                          port=self.port, database="pharmacy", query={"charset": "utf8mb4"})

    @contextmanager
    def client_defaults(self):
        with TemporaryDirectory(dir=self.home) as directory:
            options = Path(directory) / "mysql-client.ini"
            options.write_text(
                "[client]\n"
                "host=127.0.0.1\n"
                f"port={self.port}\n"
                "user=pharmacy_app\n"
                f"password={self.credentials['app']}\n"
                "default-character-set=utf8mb4\n",
                encoding="ascii",
            )
            yield f"--defaults-file={options}"

    def dump(self, destination):
        with self.client_defaults() as options:
            subprocess.run(
                [str(self.distribution / "bin" / "mysqldump.exe"), options,
                 "--single-transaction", "--no-tablespaces", "--set-gtid-purged=OFF",
                 "--column-statistics=0", "pharmacy"],
                stdout=destination, stderr=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW,
                check=True, timeout=180,
            )
        destination.seek(0)

    def restore(self, source):
        with self.client_defaults() as options:
            subprocess.run(
                [str(self.distribution / "bin" / "mysql.exe"), options, "--skip-named-commands",
                 "--binary-mode", "--local-infile=0", "pharmacy"],
                stdin=source, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                creationflags=subprocess.CREATE_NO_WINDOW, check=True, timeout=180,
            )

    def close(self):
        if self.process is None or self.process.poll() is not None:
            return
        try:
            with self._connect("pharmacy_stop", "shutdown") as connection:
                with connection.cursor() as cursor:
                    cursor.execute("SHUTDOWN")
        except pymysql.MySQLError:
            logging.warning("MySQL closed its shutdown connection before acknowledging the request.")
        try:
            self.process.wait(timeout=30)
        except subprocess.TimeoutExpired:
            logging.error("MySQL did not stop within the shutdown interval.")
            self.process.terminate()
            self.process.wait(timeout=15)

    def __exit__(self, *_):
        self.close()
