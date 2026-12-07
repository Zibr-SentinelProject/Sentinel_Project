"""Shared setup of the attack scripts: a throwaway MariaDB, the app running on it and a small browser-like client.

Needs Docker (only for the database), the packages of requirements.txt and the `file` program.
Your development database is never used: the container keeps its data in memory and is removed at the end.
"""
import html
import http.client
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlencode

import pymysql

REPO = Path(__file__).resolve().parents[3]
CONTAINER = "sentinel_attacks_db"
DB_PORT = 33307
APP_PORT = 5057
DB_PASSWORD = "attacks-only"
PASSWORD = "secret123"
SECRET = b"TOP-SECRET-CONTENT"


class Reply:
    def __init__(self, status, headers, body, seconds):
        self.status, self.headers, self.body, self.seconds = status, headers, body, seconds
        self.text = body.decode("utf-8", errors="replace")

    def header(self, name):
        found = [value for key, value in self.headers if key.lower() == name.lower()]
        return found[0] if found else None

    def titles(self):
        """The titles of the incidents listed in a page."""
        found = re.findall(r'<td><a href="/incidents/[0-9a-f-]{36}">(.*?)</a>', self.text)
        return [html.unescape(title) for title in found]


class Client:
    """Keeps cookies, does not follow redirects and sends the path exactly as given."""

    def __init__(self):
        self.cookies = {}

    def request(self, method, path, body=None, headers=None):
        headers = dict(headers or {})
        if self.cookies:
            headers["Cookie"] = "; ".join(f"{key}={value}" for key, value in self.cookies.items())
        connection = http.client.HTTPConnection("127.0.0.1", APP_PORT, timeout=60)
        started = time.monotonic()
        try:
            try:
                connection.request(method, path, body=body, headers=headers)
            except (BrokenPipeError, ConnectionResetError):
                pass  # the server answered and closed before the whole body was sent
            response = connection.getresponse()
            reply = Reply(response.status, response.getheaders(), response.read(), time.monotonic() - started)
        finally:
            connection.close()
        for key, value in reply.headers:
            if key.lower() == "set-cookie":
                name, _, rest = value.partition("=")
                content = rest.split(";")[0]
                if content in ("", '""'):
                    self.cookies.pop(name, None)
                else:
                    self.cookies[name] = content
        return reply

    def get(self, path, params=None):
        return self.request("GET", path + ("?" + urlencode(params) if params else ""))

    def post(self, path, data=None, headers=None):
        headers = {"Content-Type": "application/x-www-form-urlencoded", **(headers or {})}
        return self.request("POST", path, urlencode(data or {}), headers)

    def upload(self, data, files, disposition=None):
        """The new incident form. files: list of (file name, content)."""
        boundary = uuid.uuid4().hex
        parts = [f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode()
                 for key, value in data.items()]
        for name, content in files:
            header = disposition or f'form-data; name="files"; filename="{name}"'
            parts.append(f"--{boundary}\r\nContent-Disposition: {header}\r\n"
                         "Content-Type: application/octet-stream\r\n\r\n".encode() + content + b"\r\n")
        parts.append(f"--{boundary}--\r\n".encode())
        return self.request("POST", "/incidents/new", b"".join(parts),
                            {"Content-Type": f"multipart/form-data; boundary={boundary}"})

    def logged_in(self):
        return self.get("/incidents").status == 200


class Report:
    """Prints one line per attack. `held` means the defence worked; BREACH means the attack got through."""

    def __init__(self, title):
        self.breaches = 0
        print(f"\n{title}")

    def check(self, name, held, detail=""):
        self.breaches += not held
        print(f"  {'held  ' if held else 'BREACH'} | {name} | {detail}")

    def known_open(self, name, present, detail=""):
        """A weakness the project documents as not fixed. It does not make the script fail."""
        print(f"  {'OPEN  ' if present else 'closed'} | {name} | {detail}")

    def finish(self):
        print(f"\n{self.breaches} breach(es)")
        return 1 if self.breaches else 0


class Target:
    """The running app, three users (user1 and user2 are employees) and one incident of user1."""

    def __init__(self, work):
        self.work = work
        self.attachments = work / "files" / "attachments"
        self.attachments.mkdir(parents=True)
        # Next to the attachments folder: no request must ever be able to read it.
        (work / "files" / "secret.txt").write_bytes(SECRET)
        self.user1 = self.register("User1", "user1@example.com")
        self.user2 = self.register("User2", "user2@example.com")
        self.analyst = self.register("Analyst", "analyst@example.com")
        self.sql("UPDATE user SET role = 'ANALYST' WHERE email = 'analyst@example.com'")
        _, self.incident = self.create(self.user1, "USER1-SECRET", files=[("secret.txt", SECRET)])
        self.attachment = self.sql("SELECT id FROM attachment")[0][0]

    def sql(self, statement, params=None):
        with pymysql.connect(**connection_settings("sentinel")) as connection, connection.cursor() as cursor:
            cursor.execute(statement, params)
            return cursor.fetchall()

    def count(self, table):
        return self.sql(f"SELECT COUNT(*) FROM {table}")[0][0]

    def register(self, name, email):
        client = Client()
        reply = client.post("/register", {"name": name, "email": email, "password": PASSWORD})
        assert reply.status == 302, f"register {email}: HTTP {reply.status}"
        return client

    def create(self, client, title, description="description", severity="2", files=(), source_url=""):
        """Sends the new incident form. Returns (reply, id of the new incident or None)."""
        before = {str(row[0]) for row in self.sql("SELECT id FROM incident")}
        reply = client.upload({"title": title, "description": description, "severity": severity,
                               "source_url": source_url}, files)
        new = {str(row[0]) for row in self.sql("SELECT id FROM incident")} - before
        return reply, (new.pop() if new else None)

    def files_on_disk(self):
        base = self.work / "files"
        return sorted(str(path.relative_to(base)) for path in base.rglob("*") if path.is_file())


def connection_settings(database=None):
    return {"host": "127.0.0.1", "port": DB_PORT, "user": "root", "password": DB_PASSWORD, "database": database,
            "charset": "utf8mb4", "autocommit": True}


def start_database():
    subprocess.run(["docker", "rm", "-f", CONTAINER], capture_output=True)
    subprocess.run(["docker", "run", "-d", "--rm", "--name", CONTAINER, "--tmpfs", "/var/lib/mysql",
                    "-e", f"MARIADB_ROOT_PASSWORD={DB_PASSWORD}", "-p", f"127.0.0.1:{DB_PORT}:3306", "mariadb:11",
                    "--character-set-server=utf8mb4", "--collation-server=utf8mb4_unicode_ci"],
                   check=True, capture_output=True)
    for _ in range(120):
        try:
            pymysql.connect(**connection_settings()).close()
            break
        except pymysql.MySQLError:
            time.sleep(1)
    else:
        raise RuntimeError("the database did not start")
    with pymysql.connect(**connection_settings()) as connection, connection.cursor() as cursor:
        cursor.execute("CREATE DATABASE sentinel CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
    subprocess.run(["docker", "exec", "-i", CONTAINER, "mariadb", "-uroot", f"-p{DB_PASSWORD}",
                    "--default-character-set=utf8mb4", "sentinel"], input=(REPO / "init.sql").read_bytes(),
                   check=True)


def start_server(work):
    (work / "server_cwd").mkdir()
    environment = dict(os.environ, PYTHONPATH=str(REPO), PYTHONDONTWRITEBYTECODE="1", DB_HOST="127.0.0.1",
                       DB_PORT=str(DB_PORT), DB_USER="root", DB_PASSWORD=DB_PASSWORD, DB_NAME="sentinel",
                       SECRET_KEY=secrets.token_hex(32), ATTACHMENTS_DIR=str(work / "files" / "attachments"))
    log = (work / "server.log").open("wb")
    process = subprocess.Popen([sys.executable, "-m", "flask", "--app", "run", "run", "--port", str(APP_PORT)],
                               cwd=work / "server_cwd", env=environment, stdout=log, stderr=subprocess.STDOUT)
    for _ in range(60):
        try:
            Client().get("/login")
            return process
        except OSError:
            time.sleep(0.5)
    raise RuntimeError("the server did not start")


@contextmanager
def target():
    """Starts the database and the app, and gives a Target. Everything is removed at the end."""
    work = Path(tempfile.mkdtemp(prefix="sentinel-attacks-"))
    process = None
    try:
        start_database()
        process = start_server(work)
        yield Target(work)
    finally:
        if process:
            process.terminate()
            process.wait(timeout=10)
        subprocess.run(["docker", "rm", "-f", CONTAINER], capture_output=True)
        shutil.rmtree(work, ignore_errors=True)
