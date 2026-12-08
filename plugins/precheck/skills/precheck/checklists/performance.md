# Checklist: Performance (Architect, static only)

Precheck does not measure. Report a performance finding only when the code shows the cost clearly
(for example a remote call inside a loop over a request list), say how it grows, and mark it
code-only. "Could be slow" without a mechanism is not a finding.

1. **Work per request**: N+1 queries or remote calls inside loops over results or request items;
   calls that could be batched or cached; regex/JSONPath/ObjectMapper built per request.
2. **Unbounded work**: loading all rows without a limit; in-memory filtering, sorting or counting of
   data the database could do; request lists without a size cap that drive loops.
3. **Remote calls**: no connect/read timeout; retries without a bound or backoff; remote calls while
   holding a database transaction or lock.
4. **Memory**: whole files or result sets held in memory; caches without size limit or expiry.
