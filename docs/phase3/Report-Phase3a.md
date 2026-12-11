# Contents

1. [Introduction and Scope](#1-introduction-and-scope)
   1. [Findings Addressed](#11-findings-addressed)
   2. [Phase 1 Shortcuts in Scope](#12-phase-1-shortcuts-in-scope)
   3. [Summary of Results](#13-summary-of-results)
2. [Design Decisions by Feature](#2-design-decisions-by-feature)
   1. [Search and Sorting (R1)](#21-search-and-sorting-r1)
   2. [Forms, Real-World Text, Editing and Access Control (R2)](#22-forms-real-world-text-editing-and-access-control-r2)
   3. [Attachments (R3)](#23-attachments-r3)
   4. [File Information (R4)](#24-file-information-r4)
3. [Risk Register](#3-risk-register)
   1. [R1: Search and data access](#31-r1-search-and-data-access)
   2. [R2: Forms, real-world text, editing](#32-r2-forms-real-world-text-editing)
   3. [R3: Attachments](#33-r3-attachments)
   4. [R4: File information](#34-r4-file-information)
   5. [Phase 1 shortcuts covered](#35-phase-1-shortcuts-covered)
   6. [What we ran / what we did not / evidence](#36-what-we-ran-what-we-did-not-evidence)
   7. [Deviations cited](#37-deviations-cited)
4. [Test Evidence](#4-test-evidence)
   1. [Attack Catalogue](#41-attack-catalogue)
   2. [Negative Controls](#42-negative-controls)
   3. [Phase 2 Authorization Bypass Re-verified](#43-phase-2-authorization-bypass-re-verified)
   4. [Earlier Evidence before the changes](#44-earlier-evidence-before-the-changes)
   5. [Manual Tests after changes](#45-manual-tests-after-changes)
5. [Technical Decision Diary](#5-technical-decision-diary)

---


# 1. Introduction and Scope

## 1.1. Findings Addressed

The Phase 2 review raised a concern about how the application handled data received from the browser. This phase examines four areas: search and filtering (R1), forms (R2), file attachments (R3) and file type inspection (R4). The main focus is SQL injection, but other risks are also reviewed, including XSS, path traversal, command execution and unauthorised access to other users' data. Section 3 contains the risk register, describing each issue, how it was demonstrated, the fix applied and how it was tested. Section 4.3 also tests whether Phase 2's owner filter could be bypassed through SQL injection, using both the old and current code.

## 1.2. Phase 1 Shortcuts in Scope

Phase 1 identified 27 deliberate shortcuts made to deliver a working application quickly. Eight are directly related to this phase: comments rendered as raw HTML, missing form validation, search filtering in Python instead of SQL, unrestricted URL fetching, unsanitised incident titles and links, uploads without type or size checks, files saved and served directly from disk, and a default analyst account with a known password. Section 3.5 explains the risks they introduced and the fixes applied. The remaining twenty shortcuts are outside this phase's scope and remain unchanged.

## 1.3. Summary of Results

All 21 risks in the register were tested using two methods: 110 attack attempts against a live application with a temporary MariaDB database, and negative tests that removed each defence in a disposable copy of the code to verify that the tests failed. The defences were then restored and the tests had to pass again. Neither method found a breach. However, eight additional findings remain open because they fall outside R1–R4, including SSRF, CSRF, missing login rate limiting and security headers, and session cookies remaining valid after logout. These are documented rather than omitted. Finally, the implementation deviated from the Phase 3a checklist in twenty deliberate ways, documented in section 3.7. These were design decisions, not unresolved defects.

# 2. Design Decisions by Feature

## 2.1. Search and Sorting (R1)

### 2.1.1. What the feature does

After applying all the features demanded by R1, users can search free text in the incident title and description (q), filter by severity, state and date range, and sort by date, severity or title in ascending or descending order. All criteria can be combined and are kept in the URL (GET), so a search can be bookmarked or shared.

The requirement's "status" field is called state in the code (OPEN, PENDING, CLOSED). It is stored (column state\_id, default OPEN, foreign key to con\_state), shown in the list and detail pages, and filterable. Changing it is a Phase 3b feature.

### 2.1.2. Data flow and trust boundaries

| Parameter | Read in | Check | How it reaches SQL |
| :---- | :---- | :---- | :---- |
| q | routes/incidents.py:list\_incidents | None (no length limit) | %s parameter, %, \_ and \! escaped (incident\_repo.py:escape\_like) |
| severity | same route (URL, else cookie) | Must be 1-4  | %s parameter |
| state | same route | Must be 1-3 | %s parameter |
| sort | same route | Only date, severity, title(SORT\_COLUMNS) | Text of the ORDER BY, taken from the fixed list |
| dir | same route | Only ASC or DESC (SORT\_DIRECTIONS) | Text of the ORDER BY, taken from the fixed list |
| date\_from, date\_to | same route | Format YYYY-MM-DD (\_parse\_date); 9999-12-31 is not applied as an upper limit | %s parameter |
| Owner/role scope | Not from the user (incident\_service.py:list\_incidents) | Role from the session | i.user\_id \= %s, joined to the other conditions with AND in the same query |

### 2.1.3. Why it was vulnerable

In Phase 1 and 2 the search loaded the incidents of the user and filtered the text in Python (shortcut \#5); the text never reached SQL. So there was no SQL injection to fix in the old search: the risk appeared when R1 moved the search into SQL. Shortcut \#4 added a second problem: int(severity) failed with a 500 error on bad input.

The Phase 2 checklist also assumed that an injection could bypass the owner filter.

### 2.1.4. Mitigation applied and why it works

1. ***Values:*** Every value goes through a %s placeholder (*incident\_repo.py:search*). The driver sends the value separately from the query structure, so text like *'; DROP TABLE* stays plain data.
2. ***Sort:*** A column name cannot be a parameter. The browser sends a key (title) and the code maps it to a fixed column. Nothing the user types enters the SQL text.
3. ***Filters:*** Severity and state must be in the allowed list; an invalid value gives an empty list and the database is not called. The default\_severity cookie goes through the same check.
4. ***\*\*LIKE wildcards % and \_ are literal***: a search for 50% finds "50%" only. The escape character is “*\!*”, not a backslash, because MariaDB treats a backslash as special inside strings.
5. ***Owner/role scope:*** Decided by the service from the logged-in user; the user cannot change it. It is added with AND, so a payload in q cannot remove it.
6. ***Errors:*** An invalid filter value shows an empty table. If the database fails, search() writes the details to the log and raises a generic RepositoryError; the route shows *"The incidents could not be loaded. Please try again later."* No query or server message reaches the user.
7. ***URL state:*** The "*Clear*" link points to /incidents?severity=, which deletes the saved severity cookie; only valid severities are saved.

### 2.1.5. Decisions and alternatives rejected

* Allowlist (fixed map) instead of a regex on sort: a regex can let a wrong name through; a map cannot.
* Whitelist instead of blacklist: we list what is allowed.
* Empty table for invalid filter values: We decided to show "No incidents to show" in that case, which reveals nothing. A real database failure is different and shows the generic message.
* We use \! instead of a backslash as LIKE escape.

### 2.1.6. What this does not cover

1. q has no length limit and LIKE '%...%' cannot use an index, so a very long q on a large table can be slow (denial of service).
2. Because of the cookie fallback, a shared link without severity can show different results to different people.

## 2.2. Forms, Real-World Text, Editing and Access Control (R2)

### 2.2.1. What the feature does

Login, registration, incident creation and editing, comments, assignment and password change accept any legitimate text (apostrophes as in O'Brien, quotes, accents, emoji) and store it exactly as typed. Incidents can be edited (title, description, severity) by the creator.

### 2.2.2. Data flow and trust boundaries

| Input | Where it enters | Check on the server | Destination |
| ----- | ----- | ----- | ----- |
| Email, password | routes/auth.py(login) | Lookup by email; password compared in code with the hash (utils/security.py:verify\_password) | Database: user\_repo.py query with %s |
| Name, email, password | Registration form | Name 1-100 characters; email at most 255; password 8 characters to 72 bytes | Database: user\_repo.py:create |
| Title, description, source link | Create and edit incident | Title required, 200; description required, 10000; link optional, 500, http or https (Incident.clean\_text, shared by create and edit) | Database: incident\_repo.pywith %s |
| Comment | Add comment | Required, 10000 characters | Database: comment\_repo.pywith %s |
| Severity, analyst id | Forms | Allowed values only; analyst id must be a valid id | Database: %s |
| Stored text (all of the above) | Any page that shows it | Jinja autoescape; no safe filter | HTML page (output encoding) |

### 2.2.3. Why it was vulnerable

* Comments were rendered as raw HTML with the safe filter (shortcut \#3); as the Phase 2 report states that stored XSS in comments was confirmed.
* No input validation: lengths, empty values and formats were not checked; int(severity) and UUID(analyst\_id) returned 500 errors (shortcut \#4).
* The source link was used raw and the server could fetch any URL, including file:// (shortcuts \#6, \#7).
* Raw exception text was shown to the user (shortcut \#15).
* On a latin1 database an emoji returned a 500 error.
* Phase 2 had no edit route (5-phase2-bypass.md), so edit authorization is new in Phase 3a.

### 2.2.4. Mitigation applied and why it works

1. ***SQL:*** Every query in every repository sends values as %s parameters; SQL text is built only from fixed lists.
2. ***Real-world text:*** Because values are parameters, no escaping or stripping of quotes is needed, so text is stored unchanged. The database, the connection and the pages use utf8mb4; migrate\_attachments.py converts old tables.
3. ***Login:*** The email is passed as a parameter, and the password is checked in the code against its hash. verify\_password returns False (triggering the normal "wrong password" message) for passwords longer than 72 bytes, a missing current password, and an old plain-text row. This prevents bcrypt error messages or 500 errors from being exposed.
4. ***Output:*** Output encoding is the main control against XSS. Jinja autoescape is enabled, and safe has been removed from comments. The "Open link" button only appears for HTTP and HTTPS links, including links saved before the fix.
5. ***Validation:*** Length and required checks run on the server (the maxlength in the forms is only a convenience).
6. ***Edit authorization:*** Checked in the service on every request: only the creator may edit (authorization.py, edit permission); other users, an unassigned analyst and an admin get 404\. A closed incident cannot be edited. A denial returns 404 so that the response does not confirm that the incident exists.
7. ***Errors:*** Database errors give a generic page and the detail goes to the log; our own validation messages (ValueError) are still shown to the user.

### 2.2.5. Decisions and alternatives rejected

* Parameterize and encode on output instead of "cleaning" input: cleaning would change legitimate text (O'Brien, emoji), which R2 forbids.
* Nobody can edit or comment on a closed incident; the creator can change the severity after an analyst took the incident, with no change history.

### 2.2.6. What this does not cover

* No proper logging has been implemented.
* The following issues were identified at runtime, outside the scope of injection and file handling: no CSRF tokens, no login rate limiting, session cookies remaining valid after logout, and missing security headers.
* Account enumeration during registration ("Email already registered") and open registration are also present.

## 2.3. Attachments (R3)

### 2.3.1. What the feature does

A user can attach up to five files when creating an incident. The incident detail page lists each attachment with original name, size, type, "File info" line, uploader, date and a download link. Allowed evidence files: text and logs, PDF, PNG and JPEG images, and packet captures (pcap, pcapng), at most 5 MB each. Only users who may see the incident may download its files.

### 2.3.2. Data model

We have changed the model attributes, these are the current ones: id, incident id, original name, stored name (random), size, detected type, uploader, creation date, file info (up to 500 characters).

The original name is only metadata for display; the stored name is the attachment UUID without extension.

### 2.3.3. Data flow and trust boundaries

Three types of untrusted input are involved:

* File name and content: Both are received by `routes/incidents.py:create_incident` through the upload form.
* File validation: Before saving the file, `validate_attachment` (`utils/security.py`) checks that its content matches the allowed signature for its extension.
* File name handling: `Attachment.clean_filename` removes any path from the file name. The name is stored only as display metadata.
* File storage: The browser cannot choose where the file is saved. `save_file` generates a UUID (`stored_name`) and stores the file inside the fixed attachments folder.
* Download: `routes/attachments.py:download_attachment` receives the attachment ID, looks up the file name and its owning incident in the database, and checks the user's permission before accessing the file through `send_from_directory`.

This means the attachment ID is never used as a file path, and users cannot download another user's attachments.

### 2.3.4. Why it was vulnerable

Shortcut \#8: no validation, any type and size accepted, and the MIME type came from the client.

Shortcut \#9: files saved on the local disk and sent with send\_file, with no scanning or isolation. In Phase 2 the download address was /incidents/\<id\>/attachment with one file per incident.

### 2.3.5. Mitigation applied and why it works

1. ***Upload validation:*** We do not trust the extension, the declared type or the file name (W3): the extension selects the allowed rule and the content must match it. A .html renamed to .png fails the signature check.
2. ***Storage and naming:*** Where a file is stored matters as much as what is checked. The path is built from internally generated data (a UUID), so a name like ../../app.py cannot choose the location; the original name is stored apart as metadata.
3. ***Secure download:*** The file is found by id in the database and the incident permission is checked before reading; a path in the URL (relative, absolute, URL-encoded, double-encoded) is never a file name. If the stored name were tampered in the database, the path check still keeps the read inside the folder.
4. ***Prevention of browser rendering:*** Every download is sent with Content-Disposition: attachment, Content-Type: application/octet-stream and X-Content-Type-Options: nosniff. The folder is not served as static files.

### 2.3.6. Decision: reject or always serve as a download

**How is the content checked?** We validate content with our own closed list of file signatures (magic bytes) for the allowed types (PDF, PNG, JPEG, pcap, pcapng), and require valid UTF-8 for .txt and .log. We first used the python-magic library but it gave errors with packet captures (pcap), so we replaced it and removed the dependency. A closed list we wrote has a clear benefit: we can state and test exactly what is accepted. It also means we maintain the signatures ourselves, and like any first-bytes check it cannot see what follows the header.

**How are the files served?** We use both. Types outside the allowlist, and files whose content does not match, are rejected. For the accepted types we always serve a download, because rejection alone cannot prove that an accepted file will never be rendered as a page: a .txt or .log can contain any UTF-8 text, including HTML. Download-only with a fixed type and nosniff removes the rendering risk without refusing legitimate evidence (logs and captures cannot be proven free of HTML). Each header was removed alone and together in the negative control NC-7, and three tests failed.

### 2.3.7. What this does not cover

* Accepted files can still contain active content; they are only downloaded, never shown.
* No antivirus or sandbox.
* Names with backslashes arrive without them from the multipart parser.

## 2.4. File Information (R4)

### 2.4.1. What the feature does

For each attachment the detail page shows a "File info" line produced on the server by the file system tool, so analysts can see what the file really is whatever its extension says. It is computed once at upload and saved in file\_info (up to 500 characters).

### 2.4.2. Invocation of the system tool

The server runs: *file \--brief \-- \<path\>* without a shell, passing each argument separately, with a 5-second timeout. The only value taken from the upload is the path of the stored file, whose name is a random UUID generated by the server. The name the user chose is never part of the command.

### 2.4.3. Protection against command injection

1. No shell. Arguments are passed as a list, so *;, &&, \|, \$()* and backticks in a file name have no meaning to any interpreter.
2. The original name never reaches the command. The tool receives the internal UUID path, so a hostile name cannot even appear in the arguments.
3. \-- before the path stops a name that starts with \- from being read as an option (defence in depth, because the name is not used).
4. Timeout limits a file that makes the tool run too long.
5. Output is data. file can copy text from the file itself (for example a JPEG comment). The output is saved as text and escaped by the template, so \<script\> in it is displayed, not run.

### 2.4.4. What this does not cover

1. The tool parses attacker-controlled content; a vulnerability inside the file itself is not covered (no sandbox).
2. The description is only as good as a file; a PNG signature followed by script text is reported as "data" (R3-12), so the line informs the analyst but is not a security decision.

# 3. Risk Register

**\*Note on IDs:**

In this section, **RISK-nn** refers to a row of this register; **R1-R4** to the Phase 3a requirements; **\#n** to a shortcut of the Phase 1 list; **ATTACK-nnn** to an attack in docs/phase3/attack-catalogue.md; **M-TEST-nn** to a manual test on the deployed (docs/phase3/manual\_attacks/R1.md to R4.md); **TEST-nn** to an automated test in docs/phase3/test\_catalogue.md; **N-CONTROL-n** to a negative control (the defence was removed, the tests failed, the defence was restored); **DESV-nn** to a deviation from the checklist (table 3.7)

## 3.1. R1: Search and data access

| Risk | Feature and code location | Why it was a problem | How proved | Mitigation and why it works | How verified |
| :---- | :---- | :---- | :---- | :---- | :---- |
| RISK-01 SQL injection in the search text | R1 search: list\_incidents, incident\_repo.py:search(l. 140\) | The new SQL search put qinto a LIKE (the old Python search had no SQL injection) | attack\_r1\_search.py, q= payloads (ATTACK-002 to 005); M-TEST-01 to 03 | %sparameters: the driver sends the value apart from the query, so it is always data | TEST-01; NC-1 |
| RISK-02 SQL injection via filters and cookie | \_parse\_choice, \_parse\_date, cookie in list\_incidents | More entry points to the same sink; the cookie was trusted (\#21) and int()crashed (\#4) | attack\_r1\_search.py, severity=/state=/date\_from=/date\_to=payloads (ATTACK-006 to 021); M-TEST-04 | Server allowlist before the query; invalid value gives an empty list; values as %s | TEST-02, TEST-04; NC-1. No negative control of the validation layer |
| RISK-03 SQL injection via sortand dir | incident\_repo.py: SORT\_COLUMNS, SORT\_DIRECTIONS | Column names cannot be parameters, so they were built as text | attack\_r1\_search.py, sort=/dir=payloads (ATTACK-022 to 029), plus the analyst default-order check (ATTACK-031); M-TEST-05 | Fixed map from key to column; default date DESC; no user text reaches the SQL | TEST-03; NC-2 |
| RISK-04 LIKE wildcards act as a pattern | escape\_like | A search for 100% matched every row (correctness and cost) | attack\_r1\_search.py, wildcard literal checks (ATTACK-032, 033); M-TEST-08 | \!, %, \_escaped with ESCAPE '\!' (a backslash is special in MariaDB) | No automated test covers this; verified only by M-TEST-08. No negative control |
| RISK-05 Owner filter and injection | list\_incidents, search(i.user\_id \= %s joined by AND) | The Phase 2 checklist assumed an injection could drop the filter; not reproduced | Every row of attack\_r1\_search.py is run as user2, who owns nothing (ATTACK-001 to 033); re-verified on Phase 2 and current code in 4.3. | Owner comes from the session and is joined with AND in the same query | TEST-06, TEST-07 |

##

## 3.2. R2: Forms, real-world text, editing

| Risk | Feature and code location | Why it was a problem | How proved | Mitigation and why it works | How verified |
| ----- | ----- | ----- | ----- | ----- | ----- |
| RISK-06 Login bypass by SQL injection | UserService.authenticate, utils/security.py:verify\_password(l. 44\) | Authentication must not depend on query text | attack\_r2\_forms.py, login-bypass payloads (ATTACK-034 to 039); M-TEST-10 (the browser blocked the exact strings) | Parameterized lookup by email; password compared in code with the hash | TEST-10, TEST-11; NC-3 |
| RISK-07 SQL injection in the other forms | user\_repo, incident\_repo, comment\_repo; 37 sinks in 1-sinks.md | The class must be closed everywhere, not only in search (\#4) | attack\_r2\_forms.py, SQL-as-text round trip (ATTACK-040); M-TEST-11 | %s in every repository; severity and analyst id validated first | TEST-12, TEST-13; NC-1, NC-3 |
| RISK-08 Real-world text broken (accents, emoji) | UTF-8 in database, connection and pages; migrate\_attachments.py | On a latin1database an emoji gave HTTP 500 | attack\_r2\_forms.py, quotes/accents/emoji round trip (ATTACK-046); M-TEST-09 | Parameters (no escaping) and utf8mb4end to end | TEST-25 |
| RISK-09 Cross-site scripting | incident.html (\#3) and every page that shows user text | Comments rendered as raw HTML; stored XSS confirmed in Phase 2 and in M-TEST-12 | attack\_r2\_forms.py, XSS checks across list/detail/edit/search/date (ATTACK-041 to 045); M-TEST-12 | Autoescape; safe removed (output encoding is the control) | TEST-14, TEST-15, TEST-16, TEST-18, TEST-19, TEST-20; headless Chromium. NC-4 |
| RISK-10 Unsafe links and file://read | link\_service, is\_web\_url, Incident.source\_link (\#6, \#7) | A javascript:link was clickable; the server could read local files | Covered by attack\_generic.py's SSRF check (ATTACK-105, OPEN). Before: the server fetched any URL with no allowlist, scheme check or internal-address block, and the fetched title was stored unsanitised together with the raw link (shortcuts #6, #7) | Only httpand httpswith a host are accepted and visited | TEST-17, TEST-24. Not mitigated: requests to internal addresses (SSRF, still OPEN) and redirects |
| RISK-11 Broken access control on edit | authorization.py, edit route | The server must decide, not the interface | attack\_r2\_forms.py, edit-authorization checks (ATTACK-047 to 050); M-TEST-13 | Permission checked in the service on every request; 404 on denial (DESV-05) | TEST-39. No negative control |
| RISK-12 Database error disclosure (A10) | register\_error\_handlers, search | Raw error text and a server path reached the user (\#15, \#16) | attack\_generic.py, forced-DB-error checks (ATTACK-102 to 104); M-TEST-06 | Detail goes to the log; the user gets a fixed message | TEST-23. Database server stopped: not tested |

## 3.3. R3: Attachments

| Risk | Feature and code location | Why it was a problem | How proved | Mitigation and why it works | How verified |
| ----- | ----- | ----- | ----- | ----- | ----- |
| RISK-13 Disguised file upload | \_check\_file, validate\_attachment(\#8) | Any type was accepted and the type came from the client | attack\_r3\_attachments.py, disguised-file checks (ATTACK-051 to 059); M-TEST-14, 15 | Extension allowlist and our own closed list of first-byte signatures (python-magic failed on pcap: commits 4181cb6, 65ed91d) | TEST-31; NC-5 |
| RISK-14 Accepted files with active content | validate\_attachment(first bytes or UTF-8 only) | HTML in a .txt, or \<script\>after a PNG signature, passes | attack\_r3\_attachments.py, page.txt/polyglot.png(ATTACK-083, 085, both OPEN) | Not blocked on purpose; made harmless by download-only serving (RISK-18). Decision in 2.3: accepted but never rendered, always served as a forced download, because rejection alone cannot prove a .txt/.log is free of HTML (2.3.6) | TEST-32; DESV-12 |
| RISK-15 Oversized or too many files | MAX\_CONTENT\_LENGTH, 5 MB per file, 5 files (DESV-02) | A large upload fills memory or disk | attack\_r3\_attachments.py, size/count boundary checks (ATTACK-060 to 065); M-TEST-16, run on an earlier build) | Limits in the service and in the framework for the whole request | TEST-33, TEST-34; the automated test (attack\_r3\_attachments.py) confirms a file of exactly 5 MB is accepted |
| RISK-16 Path traversal in the upload name | Attachment.save\_file, clean\_filename (\#9) | A client name in a path can write outside the folder | attack\_r3\_attachments.py, hostile upload names (ATTACK-066); M-TEST-17, 18 | UUID name without extension, in a folder outside static/; the original name is only metadata | TEST-26; NC-6. Backslashes removed from names (DESV-14) |
| RISK-17 Path traversal and access on download | download\_attachment(\#9) | A request path could pick the file; anyone with the id could download | attack\_r3\_attachments.py, download-path manipulations and access-by-role checks (ATTACK-067 to 081); M-TEST-19, 20 | Lookup by id; permission on the incident; path built from the stored UUID | TEST-27, TEST-28, TEST-29, TEST-30; NC-G1 |
| RISK-18 Browser renders uploaded content | Headers in routes/attachments.py(\#9) | HTML or SVG served inline would run script on our origin | attack\_r3\_attachments.py, download headers and the two OPEN active-content cases (ATTACK-082 to 085). M-TEST-21 touched the same question on an earlier build | Every file is a download with a fixed type and nosniff; keeps legitimate logs and captures | TEST-32; NC-7 |
| RISK-19 Old attachments kept unsafely | migrate\_attachments.py(P23) | Old files never had their names or types checked | Before: the file was saved under its id but kept the extension taken from the uploaded name, and its type and size were never checked (shortcuts #8, #9) | Each old file is re-checked; failures are kept and listed; accounts are not migrated (DESV-04) | No automated test covers migrate\_attachments.py. Not run on a copy of a real old database |

## 3.4. R4: File information

| Risk | Feature and code location | Why it was a problem | How proved | Mitigation and why it works | How verified |
| ----- | ----- | ----- | ----- | ----- | ----- |
| RISK-20 Command and option injection | file \--brief \-- \<path\>(app/utils/file\_info.py:36, function describe\_file) | A shell reads ;, &&, \|, \$() and backticks in a name | attack\_r4\_file\_info.py, hostile file names (ATTACK-086 to 092); M-TEST-24, 25 | No shell, argument list, \--, and only the internal path (never the original name) | TEST-37; NC-8 |
| RISK-21 File-info output shown as HTML | file\_info in the detail page | The tool copies text from the file, which the attacker controls | attack\_r4\_file\_info.py, the JFIF comment with \<script\> (ATTACK-093) | Output escaped by the template | TEST-38. No negative control |

## 3.5. Phase 1 shortcuts covered

| \# | Shortcut | Status | Rows |
| :---: | ----- | ----- | ----- |
| 3 | Comments rendered as raw HTML | Fixed | RISK-09 |
| 4 | No input validation | Fixed (forms, severity, analyst id) | RISK-02, 07 |
| 5 | Search filtered in Python | Fixed | RISK-01 |
| 6 | The server fetches any URL | Partly: internal addresses and redirects are still reachable.  | RISK-10 |
| 7 | Title and link used unsanitised | Fixed | RISK-09, 10 |
| 8 | Uploads without validation | Fixed (DESV-12 residual) | RISK-13, 14, 15 |
| 9 | Files saved and served with send\_file | Partly: no antivirus scanning | RISK-16, 17, 18 |
| 10 | Default analyst with a known password (analyst@sentinel.local / analyst123), also written in the README | Fixed (create\_user.py) |  |

Shortcuts of other classes (1, 2, 11-27) are outside this phase.

## 3.6. What we ran / what we did not / evidence

| Control | Ran? | Evidence | What we did not cover |
| ----- | ----- | ----- | ----- |
| SQL injection: search, filters, cookie, sort, forms (RISK-01 to 03, 07\) | Yes: real MariaDB 11, throwaway container, 33 \+ 1 attacks, none different from expected; pytest; manual | attack\_r1\_search.py (ATTACK-001 to 033), attack\_r2\_forms.py SQL-as-text round trip (ATTACK-040); M-TEST-01 to 05, 11; NC-1, NC-2 | No negative control of the validation layer |
| Login bypass (RISK-06) | Yes | attack\_r2\_forms.py (ATTACK-034 to 039); M-TEST-10; NC-3 | — |
| Real-world text (RISK-08) | Yes | attack\_r2\_forms.py (ATTACK-046); M-TEST-09 | Migration on a copy of a real old database |
| XSS and tool output (RISK-09, 20\) | Yes: real app, no headless-browser layer needed since the check is on the served HTML | attack\_r2\_forms.py (ATTACK-041 to 045), attack\_r4\_file\_info.py(ATTACK-093); M-TEST-12 | Other browsers and by-hand click-through |
| Links (RISK-10) | Partly: SSRF checked and found still open | attack\_generic.py (ATTACK-105, OPEN) | SSRF to internal addresses is not mitigated |
| Access control: edit, list, download, assignment (RISK-05, 11, 17\) | Yes | attack\_r2\_forms.py (ATTACK-047 to 050), attack\_r3\_attachments.py(ATTACK-076 to 081), attack\_generic.py (ATTACK-094 to 099); NC-G1, NC-G2 | Every row of attack\_r1\_search.py is itself a live owner-filter check (user2 is the attacker throughout); the Phase 2 vs. current-code comparison in 4.3 confirms no bypass |
| Error disclosure (RISK-12) | Yes: tables renamed in the throwaway container | attack\_generic.py (ATTACK-102 to 104); M-TEST-06 | Database server stopped; some repositories still print errors |
| File type and content (RISK-13, 14\) | Yes | attack\_r3\_attachments.py(ATTACK-051 to 065, 082 to 085); M-TEST-14, 15; NC-5 | The two OPEN cases (page.txt, polyglot.png) are accepted on purpose and only made harmless by download-only serving; no antivirus |
| Size and number (RISK-15) | Yes | attack\_r3\_attachments.py(ATTACK-060 to 065); M-TEST-16 | — |
| Path traversal, upload and download (RISK-16, 17\) | Yes | attack\_r3\_attachments.py(ATTACK-066 to 081); M-TEST-17 to 20; NC-6, NC-G1 | — |
| Browser rendering (RISK-18) | Yes: all three headers removed together | attack\_r3\_attachments.py(ATTACK-082 to 085); M-TEST-21; NC-7 | — |
| Command injection (RISK-20) | Yes: real file program | attack\_r4\_file\_info.py (ATTACK-086 to 092); M-TEST-24, 25; NC-8 | A flaw inside file itself |
| Negative controls | Yes: throwaway copy of the repository, restored, source checked byte-identical | NC-1 to NC-8, NC-G1, NC-G2 — all OK, no WEAK TEST | No control removes the edit-authorization check or the file-info output escaping |
| Observed but outside R1–R4 | Observed, not mitigated | attack\_generic.py, six OPEN findings: SSRF, CSRF, no login rate limit, missing security headers, session valid after logout, /register reveals whether an email exists | Race conditions and dependency audit not run. Not controls: listed as open |
| Manual tests on the deployed instance | Yes, 2-3 December | docs/phase3/manual\_attacks/R1.md to R4.md | Re-run on the current build: not done |

## 3.7. Deviations cited

| ID | Deviation |
| :---- | :---- |
| DESV-01 | The requirement's "status" field is the column state (OPEN, PENDING, CLOSED), not status |
| DESV-02 | At most 5 files per incident |
| DESV-03 | Files can be uploaded only when the incident is created, not added later |
| DESV-04 | Accounts of a Phase 1 database are not migrated: plain-text passwords and a role column without ADMIN stay as they were |
| DESV-05 | A user without permission gets 404, not 403, on edit |
| DESV-06 | Nobody can edit or comment on a closed incident |
| DESV-07 | The creator can change the severity after an analyst has taken the incident, with no record of the change |
| DESV-08 | The default\_severity cookie is applied when the URL has no severity, so the same URL can show different results to different people |
| DESV-09 | An invalid filter value gives an empty list, not an error message |
| DESV-10 | Some database errors are printed to the console, not written to the log (comment\_repo.py, incident\_repo.py, user\_repo.py) |
| DESV-11 | Messages of our own validation errors (ValueError) are shown to the user, unlike database errors |
| DESV-12 | .txt and .log accept any UTF-8 text (including HTML); other types are checked by their first bytes only, so a PNG signature followed by \<script\> is accepted |
| DESV-13 | The size limit in the framework applies to the whole request (26 MiB); the per-file limit is checked only after the file is read |
| DESV-14 | A name with backslashes arrives without them from the multipart parser (..\\..\\windows.txt is shown as ....windows.txt) |
| DESV-15 | The file program was chosen over exiftool |
| DESV-16 | The output of file is saved once at upload, not computed again each time it is shown |
| DESV-17 | The download address is /attachments/\<attachment id\>; the Phase 2 address /incidents/\<id\>/attachment no longer exists |
| DESV-18 | The routes to create users from the admin panel are commented out |
| DESV-19 | Deleting users is not implemented |
| DESV-20 | Only the owner can edit the incident |

# 4. Test Evidence

The 43 automated pytest functions in tests/security/ that defend R1–R4 are indexed, one row per function with a short description, in docs/phase3/test-catalogue.md (TEST-01 to TEST-43). It is cited from the "How verified" column of the risk register (section 3).

## 4.1. Attack Catalogue

The attack catalogue (docs/phase3/attack-catalogue.md) lists 110 attempts (ATTACK-001 to ATTACK-110), including the requirement, script, payload, observed behaviour and result. It is not repeated here.

Five scripts (docs/phase3/attacks/) run the tests against a real application instance  and a temporary MariaDB 11 container. They send requests over HTTP and remove the container afterwards. Nothing is simulated: SQL queries are executed, files are uploaded and the file is invoked. A shared common.py creates the same test data for every run: two employees, one analyst, an incident owned by user1 (USER1-SECRET) and two copies of its attachment, one outside the attachments folder to test path traversal.

The tests cover SQL injection, login bypass, XSS, access control, error handling, file uploads, path traversal and shell characters in file names (R1–R4). A fifth script checks additional risks, including SSRF, CSRF, login rate limiting, security headers, session invalidation and account enumeration. Normal operations, such as accessing one's own incident or downloading an allowed file, are also tested and marked as legitimate use.

No breaches were found across the five scripts. No payload accessed another user's incident or data from another table, bypassed login, executed scripts or shell commands, or accessed files outside their designated folder.

Eight findings are marked OPEN, meaning they expose known risks that are not yet mitigated. Two concern uploads (attack\_r3\_attachments.py): a .txt file containing HTML and a PNG with an appended script are accepted (DESV-12). However, both are served as forced downloads, with a fixed Content-Type and nosniff, so their active content is not rendered.

The other six findings come from attack\_generic.py: SSRF, CSRF, no login rate limiting, missing security headers (Content-Security-Policy, X-Frame-Options and Strict-Transport-Security), session cookies remaining valid after logout, and account enumeration through /register. These issues are outside R1–R4 and are documented here pending a decision on whether to add them to the risk register.

## 4.2 Negative Controls

For each defence, the code was modified in a temporary repository copy to remove it. The relevant tests had to fail, then pass again after the original code was restored. The restored source was also checked to be byte-identical to the original. The neg\_generic.py harness automates this process and flags any test that does not fail when the defence is removed as WEAK TEST. The scripts are in docs/phase3/negative\_attacks/.

| ID | Class | Tests applied | Defence removed | Observed (without defence) |
| ----- | ----- | ----- | ----- | ----- |
| NC-1 | SQL injection, search text | The search text is pasted into the SQL instead of travelling as a parameter | 4 passed | 4 failed |
| NC-2 | SQL injection, sort and direction | sort/dir go into the query with no allowlist | 7 passed | 7 failed |
| NC-3 | SQL injection, login | The login query is built with the email pasted into it | 5 passed | 5 failed |
| NC-4 | Cross-site scripting | Comments are shown as HTML instead of through the safe-filtered escape | 1 passed | 1 failed |
| NC-5 | Disguised file upload | The file's type is decided by its extension alone, not its content | 3 passed | 3 failed |
| NC-6 | Path traversal on upload | The file is saved under the name the browser sent instead of a generated id | 4 passed | 4 failed |
| NC-7 | Rendering of uploaded content | Content-Disposition, the fixed Content-Type and nosniff are all removed together | 3 passed | 3 failed |
| NC-8 | Command injection in file info | file runs through the shell with the original (unsanitised) name | 12 passed | 12 failed |
| NC-G1 | Access control, download | The permission check is removed before a file is downloaded | 2 passed | 2 failed |
| NC-G2 | Access control, assignment | An incident can be assigned to anyone, including someone who does not handle incidents | 2 passed | 2 failed |

All ten controls returned OK: every listed test failed once its defence was removed, and none was flagged as WEAK TEST. There are no negative control for the edit-authorization check, the file-info output escaping, or the eight OPEN findings from 4.1.

## 4.3 Phase 2 Authorization Bypass Re-verified

The Phase 2 checklist assumed that an injection in a search could drop the owner filter and list another user's incidents. The Phase 2 report itself concluded no SQL injection was found, but it only tested the incident search, which was already parameterized. To check further, we built a separate user search in the Phase 2 code, only to test it, and found it was injectable: the capture in E05 (section 4.4) shows that payload returning information from other tables. No Phase 2 document describes an owner-filter bypass through this or any other route, and we found none ourselves.

For this phase we repeated the check on the Phase 2 code and on the current code, with the same payloads, as a user who owns nothing (User1) while User2 owns one incident.

| Case | Phase 2 code | Current code |
| ----- | ----- | ----- |
| Search ' OR 1=1 \-- | User2's incident not listed | Not listed |
| Search %' OR '1'='1 | Not listed | Not listed |
| Search x' OR user\_id IS NOT NULL \--  | Not listed | Not listed |
| Search ') OR 1=1 \--  | Not listed | Not listed |
| Search USER2-SECRET (a real word of her incident) | Not listed | Not listed |
| Open the incident by id | 404 | 404 |
| Download the attachment | 404 | 404 |
| Edit form | The version had no edit route | 404 |

**Result:** the bypass was not reproduced in either version. In Phase 2 the owner filter was applied by the query (WHERE i.user\_id \= %s) and the text was filtered afterwards in Python.

In the current code the search is in SQL, the owner condition is added by the service (employees only; analysts and admins see everything) and joined with AND to the text conditions in the same query, so a payload in the text stays inside the LIKE parameter and cannot drop it.

## 4.4. Earlier Evidence before the changes

Attempts made by hand before the automated tests existed. The files are in docs/phase3/evidence-phase3/.

| Evidence | What was tried | Result |
| ----- | ----- | ----- |
| E01 | SQL injection in the title of the new-incident form with a payload that tries to give a user the ADMIN role | The text was stored as a title; the role did not change |
| E02 | Upload name ../test.txt | The application renamed the file and uploaded it; no traversal |
| E03 | Upload a fake login page as an attachment, before the download-only serving mitigation (RISK-18, DESV-12) existed | The browser opened the attachment in a new tab without leaving the site (the domain stayed visible), so it looked legitimate.  This is why every download now carries Content-Disposition: attachment, a fixed Content-Type and nosniff (RISK-18); on the current code this no longer works (NC-7) |
| E05 | search\_vulnerable, a user-search method we wrote on purpose (never reachable from the application, never part of a delivered feature) to have a confirmed, working example of an unparameterized query, tested with the same kind of payload as E01–E04 | The payload returned information from other tables, as an unparameterized query would. |

## 4.5. Manual Tests after changes

Black-box tests run by hand through the browser on the deployed instance (http\://172.20.202.41) on 2-3 December 2026, with synthetic accounts and files only. That instance differs from the current code (for example, its file form accepted one file and its edit route was unavailable on 2 December), so these results are not repeated on the current build; the automated tests and the real-database run (4.1) cover the current code. The full procedures, URLs and evidence are in docs/phase3/manual\_attacks/R1.md to R4.md.

| ID | Req | Test | Result | Status |
| ----- | ----- | ----- | ----- | ----- |
| M-TEST-01 | R1 | Search ' OR 1=1 \-- and check for extra records | "No incidents to show"; no extra rows, no error | Passed |
| M-TEST-02 | R1 | Search with a DROP TABLE payload and check the data | No incidents shown; all 129 baseline rows and the 4 test records remained | Passed (interface level) |
| M-TEST-03 | R1 | Search with a UNION SELECT on the user table | No rows, marker absent, no credential data | Passed (interface level) |
| M-TEST-04 | R1 | SQL-like values in the severity and state filters | No injection or extra rows; an invalid severity stayed in the remembered default filter | No injection; filter persistence issue found |
| M-TEST-05 | R1 | SQL-like sort and dir values | All four fell back to sort=date, dir=DESC; data intact | Passed (interface level) |
| M-TEST-06 | R1 | Any visible database error or traceback | None in any tested request | Passed for tested requests |
| M-TEST-07 | R1 | Combined filters and reloadable URL | Search, severity, state, dates and sort combined; reloading the URL gave the same row | Passed |
| M-TEST-08 | R1 | Search 100% and a\_b | Treated literally; the control record was excluded | Passed (interface level) |
| M-TEST-09 | R2 | Apostrophes, quotes, accents and emoji in registration, login, incidents and comments | Read back exactly, also after editing | Passed for tested fields |
| M-TEST-10 | R2 | Three login bypass payloads | The exact strings were blocked by the browser's email check; valid-shaped variants reached the server and were rejected, no session | No bypass; exact forms blocked by the client |
| M-TEST-11 | R2 | Inert SQL-like text in registration, incident, comment and edit fields | Stored as data; no extra records or error | No injection observed |
| M-TEST-12 | R2 | HTML and script in text fields | The \<b\> marker rendered as HTML and a stored script comment ran in the submitting user's and the analyst's session | Failed (stored XSS on the deployed instance) |
| M-TEST-13 | R2 | Edit permission for unrelated user, owner and analyst | Unrelated user got 404; owner and assigned analyst could edit | Passed (404 instead of 403\) |
| M-TEST-14 | R3 | HTML content renamed to .png | Rejected with "Unsupported or invalid attachment"; no incident created | Passed |
| M-TEST-15 | R3 | .php, .sh, .js, .exe and .png.php | All five rejected; no incident created | Passed |
| M-TEST-16 | R3 | The 5 MB boundary | Over the limit rejected, but a file of exactly 5 MiB was also rejected | Failed at the exact limit |
| M-TEST-17 | R3 | Backslash path in the upload name | Accepted with a shortened name and downloadable; no traversal seen. Names with / could not be sent from a browser | Partial; no traversal observed |
| M-TEST-18 | R3 | NUL byte, long and Unicode names | Unicode and 255 characters accepted; NUL and over-255 could not be created in the browser | Partial |
| M-TEST-19 | R3 | Manipulated download paths | All four (.., encoded, double-encoded) returned 404 | Passed for tested paths |
| M-TEST-20 | R3 | Download by an unrelated employee | 404, no download | Passed |
| M-TEST-21 | R3 | Active content upload and download | .html and .svg rejected; a .txt with markup was saved as a download, not rendered. Response headers not checked | Partial |
| M-TEST-22 | R3 | Valid and invalid files together | Not possible: the deployed form accepted one file | Not testable on the deployed instance |
| M-TEST-23 | R3 | Public serving and executable permissions | .exe rejected; /static/\<file\> returned 404; file permissions not visible from the browser | Partial |
| M-TEST-24 | R4 | Shell characters in file names (;, &&, \|, \$(), backticks) | All accepted and shown literally; no command output. The deployed page did not show the file-info output | Partial |
| M-TEST-25 | R4 | A file name starting with a hyphen | Accepted and shown literally; no option error visible | Partial |

# 5. Technical Decision Diary

We have started the technical diary with this phase changes. The diary will be updated as the next phases come, it is stored in docs/technical\_diary.md.
