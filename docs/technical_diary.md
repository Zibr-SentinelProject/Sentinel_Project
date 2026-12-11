## 5. Technical Decision Diary

### 5.1 File type checking: signatures instead of python-magic - PHASE 3

R3 requires checking file content against its declared type. We initially used python-magic, but it failed on .pcap and .pcapng files, which R3 must accept. We therefore chose to maintain a closed list of file signatures instead (commits 4181cb6, 65ed91d). This makes accepted types explicit and testable, without external dependencies. However, signatures must be maintained, and header checks cannot detect content beyond the first bytes (DESV-12).

### 5.2 Active content in files: reject or force downloads - PHASE 3

Accepted text files may contain HTML or other active content. We considered rejecting potentially executable files or accepting them while forcing all downloads with a fixed Content-Type and nosniff. We chose the second option because parsing or sandboxing every file type was out of scope and could reject legitimate logs and captures. Files remain unsanitised but are never rendered (RISK-18, NC-7). E03 demonstrates the blocked attack.

### 5.3 Maximum of 5 files per incident - PHASE 3

R3 requires upload limits but does not specify a maximum file count. We considered limiting only the total request size or setting a maximum number of files per incident. We chose a limit of 5 (DESV-02), since request size alone does not prevent an incident from accumulating many files. This is a design choice rather than a requirement, so the limit and its tests should be reviewed if it proves insufficient.
