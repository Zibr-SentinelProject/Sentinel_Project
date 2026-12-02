-- All tables use utf8mb4 (accents, ñ and emoji). The connection also uses it (app/db/database.py).

DROP TABLE IF EXISTS attachment;
DROP TABLE IF EXISTS comment;
DROP TABLE IF EXISTS incident;
DROP TABLE IF EXISTS con_state;
DROP TABLE IF EXISTS con_severity;
DROP TABLE IF EXISTS user;

CREATE TABLE IF NOT EXISTS user (
    id       UUID PRIMARY KEY DEFAULT UUID(),
    name     VARCHAR(100) NOT NULL,
    email    VARCHAR(255) NOT NULL UNIQUE,
    password VARCHAR(255) NOT NULL,
    role     ENUM('EMPLOYEE', 'ANALYST', 'ADMIN') NOT NULL DEFAULT 'EMPLOYEE'
) DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS con_severity (
    id          INT(1) NOT NULL PRIMARY KEY,
    name        VARCHAR(8) NOT NULL
) DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS con_state (
    id          INT(1) NOT NULL PRIMARY KEY,
    name        VARCHAR(7) NOT NULL
) DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS incident (
    id          UUID PRIMARY KEY DEFAULT UUID(),
    user_id     UUID NOT NULL,
    analyst_id  UUID NULL,
    title       VARCHAR(200) NOT NULL,
    description TEXT NOT NULL,
    severity_id INT(1) NOT NULL,
    state_id    INT(1) NOT NULL DEFAULT 1,
    open_date   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    close_date  DATETIME NULL,
    source_url   VARCHAR(500) NULL,
    source_title VARCHAR(255) NULL,
    CONSTRAINT fk_incidents_user FOREIGN KEY (user_id) REFERENCES user (id),
    CONSTRAINT fk_incidents_analyst FOREIGN KEY (analyst_id) REFERENCES user (id),
    CONSTRAINT fk_incidents_severity FOREIGN KEY (severity_id) REFERENCES con_severity (id),
    CONSTRAINT fk_incidents_state FOREIGN KEY (state_id) REFERENCES con_state (id)
) DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS comment (
    id          UUID PRIMARY KEY DEFAULT UUID(),
    content     TEXT NOT NULL,
    author_id   UUID NOT NULL,
    incident_id UUID NOT NULL,
    timestamp   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_comments_author FOREIGN KEY (author_id) REFERENCES user (id),
    CONSTRAINT fk_comments_incident FOREIGN KEY (incident_id) REFERENCES incident (id) ON DELETE CASCADE
) DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS attachment (
    id          UUID PRIMARY KEY DEFAULT UUID(),
    incident_id UUID NOT NULL,
    filename    VARCHAR(255) NOT NULL,
    filetype    VARCHAR(100) NOT NULL,
    filesize    INT UNSIGNED NOT NULL,
    stored_name VARCHAR(255) NOT NULL,
    file_info   VARCHAR(500) NULL,
    uploader_id UUID NOT NULL,
    uploaded_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_attachments_incident FOREIGN KEY (incident_id) REFERENCES incident (id) ON DELETE CASCADE,
    CONSTRAINT fk_attachments_uploader FOREIGN KEY (uploader_id) REFERENCES user (id)
) DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

INSERT IGNORE INTO con_severity (id, name)
VALUES (1, 'LOW'), (2, 'MEDIUM'), (3, 'HIGH'), (4, 'CRITICAL');

INSERT IGNORE INTO con_state (id, name)
VALUES (1, 'OPEN'), (2, 'PENDING'), (3, 'CLOSED');

-- First admin: without one nobody could change roles (only an admin can).
-- The password is stored as a bcrypt hash (the login password is admin123, change it after the first login).
INSERT IGNORE INTO user (name, email, password, role)
VALUES ('Admin Inicial', 'admin@sentinel.local', '$2b$12$9zcCYp4BRiAZCjQbFiT7PO9rgMX4Kji3oM2TNvsHAXkxHjUjJkACe', 'ADMIN');

-- First analyst, to handle incidents.
-- The password is stored as a bcrypt hash (the login password is still analyst123, change it after the first login).
INSERT IGNORE INTO user (name, email, password, role)
VALUES ('Analista Inicial', 'analyst@sentinel.local', '$2b$12$U61bOfH1oi84eC03C./vK.oQvjdLmoKYG.c2j1EuKWF/MVIBjrAlu', 'ANALYST');
