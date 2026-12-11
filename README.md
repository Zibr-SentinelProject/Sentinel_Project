# Sentinel_Project

Sentinel is a small Flask app to report and follow security incidents. Employees open incidents, analysts handle them and admins manage the users.

- **Phase 1:** the first version of the app (incidents, comments, attachments).
- **Phase 2:** attack surface, authentication and access control (see [Phase 2: security](#phase-2-security)).
- **Phase 3a:** advanced search, real-world forms, file uploads and command injection in file info (see [Phase 3a: search, forms and output](#phase-3a-search-forms-and-output)).

## Models

Plain Python classes in `app/models/`. They hold data and simple rules, no database code.

| Model | What it is |
|-------|------------|
| `User` | Base user (`name`, `email`, `password`). Subclasses: `Employee`, `Analyst` and `Admin`. Each role is a class that answers yes/no questions called capabilities (`view_all_incidents()`, `handle_incidents()`, `admin_all_users()`). `ROLE_CLASSES` maps the `role` column of the database to its class. |
| `Incident` | A reported incident: title, description, severity (LOW/MEDIUM/HIGH/CRITICAL), state (OPEN/PENDING/CLOSED), dates, reporter and assigned analyst. |
| `Comment` | A message written by a user on an incident. |
| `Attachment` | A file uploaded to an incident. |

The tables live in `init.sql`.

## Layers

A request goes top to bottom. Each layer only talks to the one below it.

```
Browser -> routes -> services -> repositories -> database (MariaDB)
           app/routes  app/services  app/repositories  app/db
```

- **routes** (`app/routes/`): Flask blueprints. Read the request, call a service, render a template from `app/templates/`.
- **services** (`app/services/`): business rules (e.g. who can see which incident). `factory.py` is the only file that connects services to the database.
- **repositories** (`app/repositories/`): all the SQL (parameterized queries). Return model objects.
- **models** (`app/models/`): the data classes above.

## Repository contents

### Application (`app/`)

| Folder | What's inside |
|--------|---------------|
| `db/` | Database connection (`database.py`). |
| `models/` | `User` (with `Employee`, `Analyst` and `Admin`), `Incident`, `Comment` and `Attachment`. |
| `repositories/` | All the SQL. `abc_repo.py` is the abstract base class every repository extends. |
| `services/` | Business rules. `authorization.py` decides who can do what. `factory.py` wires services to repositories, and `link_service.py` fetches the page title of an incident's source link. |
| `routes/` | Flask blueprints, one per area (see below). |
| `templates/` | Jinja2 pages. `base.html` is the shared layout. |
| `utils/` | `security.py`: password hashing and checking with bcrypt, and the check of attachments. `file_info.py`: runs `file` on an attachment. |
| `static/` | Stylesheet (`css/style.css`) and favicon (`img/favicon.svg`). |

### Routes (`app/routes/`)

| File | Handles |
|------|---------|
| `common.py` | Home page, `current_user()`, the `requires_permission(action)` decorator and the error handlers. |
| `auth.py` | Register, log in, log out (POST) and change password. |
| `incidents.py` | List (search, filters, sorting), create, view, edit, assign and close incidents. |
| `comments.py` | Comments on an incident. |
| `attachments.py` | Download an attachment by its id (`/attachments/<id>`). |
| `users.py` | List users and change roles (admins only). The routes to create users (`/users/new`) are commented out (see below). |

### Tests and docs

| Path | What's inside |
|------|---------------|
| `tests/unit/` | Tests for models, repositories, services and the authorization rules. |
| `tests/functional/` | Tests of the whole app through the Flask test client: login and sessions, access to other users' incidents and routes (`test_access_other_routes.py`), roles over HTTP, user management and error redirects. |
| `tests/security/` | Tests of the Phase 3 attacks (R1 to R4): SQL injection, login bypass, XSS, path traversal, download authorization and hostile file names. |
| `docs/phase3/Report-Phase3a.md` | Phase 3a report: requirements, risk register, deviations and test evidence. |
| `docs/phase3/test-catalogue.md` | One row per automated pytest function in `tests/security/` (TEST-01 to TEST-43), cited from the risk register. |
| `docs/phase3/attack-catalogue.md` | The 110 manual and scripted attack attempts (ATTACK-001 to ATTACK-110) behind the risk register. |
| `docs/phase3/manual_attacks/` | Manual test notes by requirement (R1.md to R4.md), cited as M-TEST-nn. |
| `docs/phase3/negative_attacks/` | Negative controls (`neg_generic.py`): each defense removed on a throwaway copy, confirmed to fail, then restored. |
| `docs/Sentinel-Project-Report.md` | Phase 1 security and design report. |
| `docs/phase2/Sentinel-Phase2-Report.md` | Phase 2 report: attack surface, authentication and access control. Its images are in `docs/phase2/media/`. |
| `docs/phase2/Phase2-Sentinel.pdf` | The same Phase 2 report as a PDF. |
| `docs/phase2/media/` | Screenshots used in the Phase 2 report (XSS pop-up, saved-URL test, 404 page). |
| `docs/phase2/evidence-phase2/` | Evidence of the tests: `E01.json` (ffuf directory scan) and `E02.txt`. |

### Project files (root)

| File | Purpose |
|------|---------|
| `run.py` | Entry point. Exposes the `app` variable that Flask looks for. |
| `init.sql` | Creates the tables. It creates no users. |
| `create_user.py` | Creates a user, or sets a new password, from a terminal on the server. |
| `Dockerfile` | Image for the web app. |
| `docker-compose.yml` | Web app + MariaDB for development. |
| `env.example` | Template for your `.env` (database, secret key and cookie settings). |
| `requirements.txt` | Python dependencies. |
| `pyproject.toml` | `ruff` and `pytest` configuration. |
| `.github/workflows/ci.yml` | CI that runs on every push and pull request. |

## Phase 2: security

Phase 2 fixed the incident INC-2026-001 (an IDOR: changing the ID in the URL showed the incident of another user) and its root cause: the app loaded an object without checking if the user could see it.

### Authentication

- **Passwords:** stored as salted bcrypt hashes (`app/utils/security.py`), never in plain text. Length: 8 characters minimum, 72 bytes maximum (a limit of bcrypt).
- **Login:** the same error message for a wrong email or a wrong password. A dummy hash is checked when the email does not exist, so the response time does not show which emails are registered.
- **Session:** Flask signed cookie (`session`) with only `user_id` and `user_name`. The role is never stored in it: `current_user()` loads the user and the role from the database on every request.

| Setting | Value |
|---------|-------|
| `SECRET_KEY` | Read from the environment (`.env`). Use a long random value. |
| `SESSION_COOKIE_HTTPONLY` | `True` |
| `SESSION_COOKIE_SAMESITE` | `Lax` |
| `SESSION_COOKIE_SECURE` | From the `SESSION_COOKIE_SECURE` variable (`false` by default, for local HTTP). Set it to `true` when the app is served over HTTPS. |
| `PERMANENT_SESSION_LIFETIME` | 2 hours, renewed on every request (`SESSION_REFRESH_EACH_REQUEST`), so it is an inactivity timeout. |

- `session.clear()` runs at login, register and logout (no session fixation). `session.permanent = True` is set at login and register so the 2 hours apply.
- Logout is a `POST` route, so another site cannot log the user out with a link or an image.

### Authorization

Three roles. Every account created in `/register` is an `Employee`; only an `Admin` can change a role (and nobody can change their own).

| Role | Can do |
|------|--------|
| Employee | Report incidents. See, comment on and download the attachments of their own incidents. |
| Analyst | See all incidents. Take free incidents, comment on and close the ones assigned to them. |
| Admin | Manage users (list, change roles). Read every incident. Cannot handle incidents. |

One mechanism decides everything, in `app/services/authorization.py`:

- `authorize(user, action, incident=None) -> bool` is the only code that reads the role capabilities and compares the creator or the assigned analyst of an incident. It denies by default.
- `require(user, action, incident=None)` calls `authorize` and raises `AccessDeniedError` if the answer is no: **404** when the action is about an incident (the app does not confirm it exists), **403** when there is only a role (managing users).
- `IncidentService.get_incident(user, id, action)` loads an incident and checks the permission in the same step. Every operation on an incident (view, comment, download, assign, close) uses it.
- Routes that do not depend on a specific object (`/users`...) use the `@requires_permission(action)` decorator.
- Nothing from the browser is trusted: IDs, roles and hidden fields are checked on the server (for example, the analyst of an assignment must be allowed to receive incidents).

### Pending and decisions

- **Creating users from the admin panel is disabled.** The routes `GET` and `POST /users/new` in `app/routes/users.py` are commented out, and nothing links to the page `new_user.html`. Anyone can already register freely (`/register`) and an admin can change roles (`POST /users/<id>/role`), so keeping the route would make the attack surface bigger without any benefit. `UserService.create_user()` is kept, and the group still has to comment it out while the free registration is available. If registration is closed, enable the routes again and add a link in `users.html`.
- **Deleting users is not implemented**, to avoid orphan tickets: incidents point to the user who created them and to the analyst assigned to them, and they would be left without an owner.

## Phase 3a: search, forms and output

- **Search and sorting** (`GET /incidents`). All the parameters are optional, can be combined and live in the URL, so a search can be bookmarked or shared:

  | Parameter | Meaning |
  |-----------|---------|
  | `q` | Text searched in the title and the description. `%` and `_` are searched as plain text. |
  | `severity` | 1 to 4 (Low, Medium, High, Critical). |
  | `state` | 1 to 3 (Open, Pending, Closed). |
  | `date_from`, `date_to` | `YYYY-MM-DD`, both days included. |
  | `sort` | `date` (default), `severity` or `title`. |
  | `dir` | `DESC` (default) or `ASC`. |

  Every value goes to the database as a `%s` parameter. `sort` and `dir` are the only pieces that become SQL text, and they come from a fixed list (`SORT_COLUMNS` in `incident_repo.py`); anything else falls back to the default.
- **Wrong filters show an empty list, not an error.** A severity, state or date that is not valid shows "No incidents to show". If the database query fails, a generic message is shown and the detail is only written in the log.
- **Form limits**, checked on the server: title (required, 200 characters), description (required, 10000), comment (10000), name (required, 100), email (255) and source link (500, only `http://` or `https://`).
- **Edit an incident** (`/incidents/<id>/edit`): title, description and severity. Only the creator can, checked on the server; nobody can edit or comment on a closed incident.
- **Comments are escaped** (the `|safe` filter was removed), so HTML in a comment is shown as text.
- **utf8mb4** in the tables (`init.sql`), the server (`docker-compose.yml`) and the connection, so accents and emoji work. `init.sql` only runs on an empty database: an older one is converted by `migrate_attachments.py` (see below).
- **Database errors** in any page (login, register, comments...) show a generic page; the SQL error is only in the log.
- **Debug mode is off by default.** Turn it on only on your own machine: `FLASK_DEBUG=1 docker compose up`.

- **Attachments:** up to 5 files per incident (`Attachment.MAX_ATTACHMENTS`), 5 MB each, only when the incident is created. All of them are checked before any is saved; if one fails, nothing is created and the message says which one and why. They are stored outside `static/`, named with their id and without extension, and downloaded by id (`/attachments/<id>`) after checking the permission on the incident.

- **File info:** when a file is uploaded, the app runs `file --brief -- <internal path>` (list of arguments, no shell, 5 s limit, `app/utils/file_info.py`). Only the internal path (the id) is passed, never the original name. The output is saved in `attachment.file_info` (500 characters at most) and escaped on the page. If `file` fails, the upload still works and the page shows "Not available". We chose `file` over `exiftool` (it shows less metadata and parses fewer formats) and saving at upload over running it on every visit. The Docker image installs it; without Docker, install the `file` package.

### Old databases: migrate, do not reset

`init.sql` drops the tables, so it is only for new databases. To keep the attachments of an older one we chose to **migrate** them with `migrate_attachments.py`. Make a backup of the database and of the attachments folder first, then run:

```bash
python migrate_attachments.py                              # without Docker
docker compose run --rm web python migrate_attachments.py  # with Docker
```

It converts every table to `utf8mb4`, adds the new attachment columns (and fills `file_info`), sets the uploader to the creator of the incident and the date to its opening date, renames each file to its id, and detects the type again from the content. It deletes nothing and can be run again. Files that are missing or fail the checks are printed at the end (they are kept as `application/octet-stream`). **It does not migrate accounts or other changes of older versions.** A Phase 1 database stores plain-text passwords and has no `ADMIN` role, so its old accounts cannot log in after the migration.

### Decisions kept on purpose

- **The status is called `state`** (`OPEN`, `PENDING`, `CLOSED`), not `status` with "in progress". It already existed, has a default of `OPEN` and a foreign key to `con_state` (the database rejects other values), so we did not add a second column.
- **The severity cookie stays.** The severity chosen in the filter is remembered and applied when the URL has no `severity`. The price: a shared link without `severity` can show different results to different people. The value is checked like any other, so a changed cookie cannot break the page.
- **The creator can change the severity** when editing, even after an analyst has judged it. The brief asks for it; there is no record of who changed what or when.
- **Errors are printed, not logged**, in `comment_repo.py` and `incident_repo.py` (`create`): the project has no logging setup yet. `search` and `update_details` do use `logging`.

### Phase 1 shortcuts: injection and files

Status of the entries of the Phase 1 report (section 5) about injection and files.

| # | Shortcut | Status |
|---|----------|--------|
| 3 | Comments rendered as raw HTML | Fixed: escaped like any other text. |
| 4 | No input validation | Fixed for the forms (see "Form limits"), the severity and the analyst id. |
| 5 | Search filtered in Python | Fixed: parameterized query. |
| 6 | The server fetches any URL | **Partly:** only `http` and `https` (no `file:`). Internal addresses are still reachable (SSRF). |
| 7 | Unsafe source link and title | Fixed: only `http` and `https` links are saved or shown as links; the title is escaped. |
| 8 | Uploads without validation | Fixed: size limits and type checked from the content. |
| 9 | File storage and download | **Partly:** random names outside `static/`, download after a permission check. No virus scanning. |
| 15 | Raw exception text shown to the user | **Partly:** internal messages of libraries and of the system are no longer shown; our own validation messages are. |
| 21 | Preferences cookie trusted | Fixed: the value is checked like a filter of the URL. |

### Known risks (not fixed in this phase)

No CSRF tokens, no HTTPS and Secure cookie by default, server requests to internal addresses (SSRF), no login rate limit, no security headers and open registration.

## Run in development (Docker)

Needs Docker with Compose.

```bash
docker compose up --build
```

There are **no default accounts**. With the app running, create the first admin in another terminal:

```bash
docker compose exec web python create_user.py
```

Then open http://localhost:5000 and log in. Employees can register themselves; the admin can give them another role.

> **Port 5000 already in use?** If you get `ports are not available: ... 0.0.0.0:5000: bind: address already in use`, another program is using port 5000 on your machine. On macOS this is usually **AirPlay Receiver** (System Settings → General → AirDrop & Handoff → turn off "AirPlay Receiver"). It can also happen on Windows or Linux with any other app on that port. To fix it, either free the port or change the host port in `docker-compose.yml` (for example `"8080:5000"`) and open http://localhost:8080 instead.

The code folder is mounted into the container, so edits reload automatically. The database is created from `init.sql` the first time only. To reset it:

```bash
docker compose down -v
```

`docker-compose.yml` uses a fixed `SECRET_KEY` only for development. Do not use it in production. Debug mode is off by default; to turn it on (on your own machine only), run `FLASK_DEBUG=1 docker compose up`.

## Run without Docker

You need Python 3.12, a MariaDB server (10.7 or later; MySQL does not work, the tables use the `UUID` type) and the `file` program. In production, set `ATTACHMENTS_DIR` to a folder outside the code.

```bash
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp env.example .env        # then edit it with your database data and a long random SECRET_KEY
mysql -u <user> -p <db_name> < init.sql
python create_user.py          # create the first admin
flask --app run run            # add --debug only on your own machine
```

`create_user.py` only works with access to the server and its `.env` (protect it with `chmod 600 .env`). It asks for the password without showing it. If the email already exists, it can set a new password, for example for an old account. **Servers installed with an earlier version still have the old default accounts: change their passwords.**

## Tests and lint

```bash
pytest
ruff check .
```

---
(CC) Proyect developed by Potato Team - Dani, Yaxche and Wara
