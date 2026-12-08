# Checklist: SQL and query efficiency (Architect, static only)

Precheck does not run `EXPLAIN ANALYZE`; that belongs to a full service review. Check by reading the
query and the migrations.

1. **Find every query the change adds or alters**: query builders, `@Query`, JdbcTemplate SQL,
   dynamic `WHERE` built from filters (each filter combination is a different query).
2. **Index for every new filter**: each column newly used in `WHERE`, `JOIN` or `ORDER BY` — is there
   an index in `db/migration` whose leading columns match? Composite index order vs filters.
   Include the tenant or account column in the check if the system has one.
3. **Index killers**: a function or cast on the column (`lower(col)`, `col::text`), a leading wildcard
   (`LIKE '%x'`), `OR` across columns, type mismatch with the parameter.
4. **Unbounded or costly**: no `LIMIT` on a search; `COUNT(*)` over a large filtered set per request;
   deep `OFFSET`.
5. **Injection safety**: values bound as parameters, never concatenated (also a Security item).
6. **Migrations**: new columns nullable or defaulted; no table rewrite on a large table without a
   plan; `CREATE INDEX` on a large table (consider `CONCURRENTLY` where the team does so).
