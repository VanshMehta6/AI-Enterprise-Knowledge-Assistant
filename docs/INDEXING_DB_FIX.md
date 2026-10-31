# Indexing / FTS5 recovery fix

## Root cause

`chunks_fts` is created as a regular, contentful FTS5 table. Earlier cleanup code
used the FTS5 `delete-all` special command, which is only valid for contentless
or external-content FTS5 tables. The resulting `OperationalError` was swallowed
by cleanup code, leaving stale FTS rowids behind. Later indexing reused those
rowids and raised `sqlite3.IntegrityError: constraint failed`.

## Fix

- Clear regular FTS5 rows with `DELETE FROM chunks_fts`.
- When chunk insertion detects an integrity conflict, roll back the chunk batch,
  rebuild FTS rows from authoritative `chunks` data, then retry once.
- Apply correct FTS cleanup to DB clear and backup wipe paths.
- Add regression test for stale FTS rowid recovery.

## Recovery for existing installs

Keep a backup of app data before upgrading. After installing this build, force
rescan affected folders. Existing source documents are not modified. The index
is rebuilt from those documents.
