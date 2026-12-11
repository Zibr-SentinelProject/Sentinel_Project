# Automated Test Catalogue

Every automated test in `tests/security/` that defends R1–R4, one row per pytest function. `TEST-nn`
identifies a function, not a single run: a parametrized function (one row, several `@pytest.mark.parametrize`
cases) is one `TEST-nn`. The id is cited from the risk register (section 3) as "How verified".

## R1: Search (tests/security/test_r1_search_injection.py)

| ID | Test | What it checks |
| :---- | :---- | :---- |
| TEST-01 | test_the_search_text_travels_as_a_parameter | q carries three SQL payloads; none reaches the query text, all reach it as a bound parameter, and the owner filter stays in the query |
| TEST-02 | test_a_payload_in_a_filter_never_reaches_the_database | severity/state/date_from/date_to with a payload: the request succeeds and no search query is even run |
| TEST-03 | test_a_payload_in_the_order_is_replaced_by_the_default | sort/dir with a payload: the query falls back to the default ORDER BY, the payload is absent from it |
| TEST-04 | test_a_payload_in_the_severity_cookie_never_reaches_the_database | A payload in the default_severity cookie: no search query is run and the payload is absent from every query sent |
| TEST-05 | test_a_payload_instead_of_an_incident_id_is_not_even_a_route | A payload in the URL where an incident id is expected: Flask's own UUID converter rejects it (404) before any query |

## R1/R2: Extra coverage (tests/security/test_attack_gaps.py)

| ID | Test | What it checks |
| :---- | :---- | :---- |
| TEST-06 | test_payloads_in_the_text_and_the_order_at_once_keep_the_owner_filter | Every R1 parameter carries a payload in the same request: the owner filter and the default order still apply |
| TEST-07 | test_payloads_in_every_search_parameter_at_once_run_no_search | Same, but checks no incident query runs at all and no payload text reaches any query |
| TEST-08 | test_a_date_with_html_is_not_reflected_as_html | An XSS payload in date_from/date_to is shown escaped, not as HTML |
| TEST-09 | test_a_delay_payload_travels_as_a_parameter | A time-delay payload (SLEEP) in q travels as a bound parameter, never as query text |

## R2: Forms, login and XSS (tests/security/test_r2_forms.py)

| ID | Test | What it checks |
| :---- | :---- | :---- |
| TEST-10 | test_a_login_bypass_in_the_email_does_not_log_in | Three login-bypass payloads in the email field: no session is created, the payload reaches the database only as a parameter |
| TEST-11 | test_a_login_bypass_in_the_password_does_not_log_in | Same payloads in the password field: login is rejected (401) |
| TEST-12 | test_register_sends_the_values_as_parameters | A SQL payload in the registration name is stored as a parameter, never as query text |
| TEST-13 | test_the_incident_forms_send_the_values_as_parameters | The same payload through incident create, edit and comment: always a parameter |
| TEST-14 | test_the_title_and_description_are_shown_as_text | An XSS payload in title/description is shown escaped on the list, detail and edit pages |
| TEST-15 | test_a_user_name_with_html_is_shown_as_text | An XSS payload in the registered name never renders as a tag on the pages that show it |
| TEST-16 | test_the_search_text_is_not_reflected_as_html | An XSS payload typed into the search box is not reflected as HTML on the results page |
| TEST-17 | test_the_title_of_the_external_page_is_shown_as_text | A hostile page title fetched from a source link is shown escaped, not executed |
| TEST-18 | test_a_rejected_form_shows_what_was_typed_as_text | A rejected new-incident form (invalid severity) echoes the typed XSS payload escaped |
| TEST-19 | test_a_rejected_edit_shows_what_was_typed_as_text | Same, on the edit form |
| TEST-20 | test_an_old_javascript_link_is_not_clickable | A `javascript:` link saved before validation existed is never rendered as a clickable href |
| TEST-21 | test_an_assignment_with_a_payload_instead_of_an_id_changes_nothing | A SQL payload instead of an analyst id leaves the incident unassigned |

## R2: Extra coverage (tests/security/test_attack_gaps.py)

| ID | Test | What it checks |
| :---- | :---- | :---- |
| TEST-22 | test_a_bypass_aimed_at_a_real_account_does_not_log_in | Two bypass payloads built around a real email still fail to log in, and travel only as parameters |
| TEST-23 | test_a_database_error_on_any_page_shows_a_generic_page | A forced database error on four different pages (comment, register, detail, download) shows a generic message, never the table name or a traceback |
| TEST-24 | test_a_source_link_with_sql_travels_as_a_parameter | A SQL payload inside a source URL is stored as a parameter, never as query text |
| TEST-25 | test_quotes_accents_and_emoji_survive_every_form | Apostrophes, quotes, accents and emoji round-trip unchanged through registration, login, incident creation, editing, comments, search and password change |

## R3: Attachments (tests/security/test_r3_attachments.py)

| ID | Test | What it checks |
| :---- | :---- | :---- |
| TEST-26 | test_a_path_in_the_upload_name_writes_only_inside_the_folder | Four hostile upload names (`../`, `../../etc/passwd`, backslash path, absolute path) all land only inside the attachments folder, under the attachment's own id |
| TEST-27 | test_a_path_in_the_download_address_reads_nothing | Five manipulated download addresses (relative, encoded, double-encoded, absolute) never return a file outside the folder |
| TEST-28 | test_a_tampered_stored_name_cannot_leave_the_folder | A stored_name changed by hand in the database to a path outside the folder: the download returns 404, nothing is read |
| TEST-29 | test_a_download_without_login_goes_to_the_login | A logged-out request to a download URL is redirected to login, the file content is never returned |
| TEST-30 | test_the_stored_file_is_not_served_as_a_static_file | The attachments folder is not reachable through Flask's own static-file route |

## R3: Extra coverage (tests/security/test_attack_gaps.py)

| ID | Test | What it checks |
| :---- | :---- | :---- |
| TEST-31 | test_a_disguised_file_creates_nothing_and_writes_nothing | Nine disguised files (wrong extension, double extension, active content under an allowed extension) are all rejected before anything is written to disk |
| TEST-32 | test_an_accepted_file_with_active_content_is_only_downloaded | The two accepted-on-purpose cases (HTML inside .txt, script after a PNG signature) are always served as a forced download with a fixed type and nosniff |
| TEST-33 | test_five_files_of_the_maximum_size_are_accepted | Five files at exactly the per-file size limit are all accepted on one incident |
| TEST-34 | test_a_file_name_as_long_as_the_column_is_accepted | A file name at exactly the database column's length limit is accepted and stored unchanged |
| TEST-35 | test_a_longer_path_in_the_download_address_reads_nothing | Two longer path-escape attempts on the download address (including one appended after a real attachment id) read nothing outside the folder |
| TEST-36 | test_an_absolute_stored_name_cannot_be_downloaded | A stored_name changed by hand to an absolute path elsewhere on disk: the download returns 404 |

## R4: File info (tests/security/test_r4_file_info.py, tests/security/test_attack_gaps.py)

| ID | Test | What it checks |
| :---- | :---- | :---- |
| TEST-37 | test_a_hostile_name_runs_nothing_and_is_not_read_as_an_option | Seven file names with shell metacharacters or a leading dash run no command and are not read as an option of `file`, against the real `file` program |
| TEST-38 | test_script_text_that_the_real_file_program_copies_is_shown_as_text | Text the real `file` program copies from a JPEG comment (a script tag) is shown escaped on the incident page, never executed |

## Access control: a third user (tests/security/test_attack_gaps.py)

| ID | Test | What it checks |
| :---- | :---- | :---- |
| TEST-39 | test_a_third_user_gets_nothing_of_the_incident | A user who is neither the creator nor an analyst gets nothing of another user's incident across seven routes (list, search, detail, edit, download), including when the search text itself tries to reveal it |

## Accounts (tests/security/test_server_accounts.py)

| ID | Test | What it checks |
| :---- | :---- | :---- |
| TEST-40 | test_the_database_script_creates_no_users | init.sql never inserts a user row: there is no default account shipped with the schema |
| TEST-41 | test_it_creates_an_admin_with_a_hashed_password | create_user.py stores a bcrypt hash, never the typed password |
| TEST-42 | test_a_wrong_answer_creates_nothing | An invalid email, role or password (or two passwords that do not match) creates no account |
| TEST-43 | test_an_existing_account_gets_a_new_password_only_if_confirmed | Resetting an existing account's password only happens when the operator confirms it |
