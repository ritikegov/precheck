# Checklist: Correctness (Architect)

Bugs that give wrong results, lose data or block users. Apply to the changed code and the paths
that call it. Each item: what to check [the kind of bug it catches].

1. **Boundaries and units**: inclusive or exclusive at each end of every range; do validator, code,
   docs and seed data agree? Percent vs fraction, minor vs major currency, seconds vs millis;
   rounding per item or per total. [A value exactly on a band limit matched nothing.]
2. **Maps, merges and matching**: `map.put` in a loop where keys repeat; matching incoming items to
   stored ones without ids (two items claiming one record); write order vs unique constraints.
3. **Same checks on every write path**: create, update, bulk, import, draft — does each new or
   changed rule run on all of them? Bulk vs single: same validation and side effects.
4. **Partial updates**: omitted vs null vs default; primitive types (`int`, `boolean`) in requests that
   cannot be omitted; fields documented as unchangeable silently changed or silently ignored.
5. **Dates and validity**: time zones, end-of-day, open-ended ranges, overlapping validity periods.
6. **Ordering and determinism**: results relied on in an order the query does not guarantee; sets
   iterated where order matters.
7. **Pagination and sync**: offset/limit defaults and maximums; `lastChangedSince` style sync that
   skips records updated in the same millisecond.
8. **Concurrency**: check-then-act without a lock or unique constraint; shared mutable state in
   singletons; optimistic-lock (`rowVersion`) not checked on update.
9. **Error handling**: swallowed exceptions; broad `catch (Exception)`; wrong status or error code;
   errors that hide which item in a bulk request failed.
10. **Missing or optional data**: null from a dependency or an optional field dereferenced; empty list
    vs null treated differently.
11. **Validation and limits**: size/format validation matching the database column; unbounded lists.
12. **Calls to other services**: response fields read without checking; timeouts; errors from the
    other service passed on as a clear error.
13. **Backward compatibility**: renamed/removed request or response fields; changed Kafka payloads;
    changed enum values; migration that breaks existing rows.
14. **Personal data**: PII decrypted or logged where it was not before.
15. **Resources**: streams, connections, locks released on the error path.
16. **Comments and docs** that now contradict the changed code.
