# Edge-case catalogue (for choosing unit tests)

Pick the categories that fit each changed input, state and dependency. Work out the expected
result from the docs, the callers or the business rule first, never from what the code does.

1. **Numbers**: 0, 1, -1, smallest and largest allowed, one past each; fractions where integers are
   expected; very large values and overflow; numbers sent as strings; units (percent vs fraction,
   seconds vs milliseconds).
2. **Ranges and bands**: exactly on each limit, just below, just above; gaps and overlaps between
   ranges; inverted (from > to) and empty (from = to) ranges; a value in no range or in two.
3. **Strings and ids**: empty, whitespace only, leading/trailing spaces, max length and one over;
   case variants of codes; unknown enum values; unicode and quotes; an unknown id, a malformed id,
   an id from another tenant, a deleted record's id.
4. **Collections**: empty list, one item, many, the maximum and one more; duplicates; conflicting
   items; nested lists missing, null or empty; unknown extra fields.
5. **Optional, null and missing**: each optional field omitted, null, empty and set; an optional
   feature on a record it does not apply to; partial updates keep omitted fields; documented
   defaults are applied.
6. **Dates and time**: start = end, start after end, open-ended ranges, time zones and day
   boundaries, epoch millis vs seconds, past and future dates where only one is valid.
7. **State and lifecycle**: every allowed transition and one forbidden one; update or delete of a
   deleted record; the second save of the same data; `rowVersion` / optimistic-lock mismatch.
8. **Repetition and order**: the same request twice (idempotency); the same message twice;
   bulk items in a different order.
9. **Configuration**: each flag on and off; a missing property and its default.
10. **Dependencies**: a downstream service, database or API returns an error, empty
    data or times out; the error reaches the caller with a clear message.
11. **Tenancy and roles**: a record from another tenant, account or user is never returned or changed;
    parent and child ids where tenants or organisations are nested.
12. **Bulk**: bulk and single paths run the same validation and produce the same side effects.
