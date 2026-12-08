# Checklist: Scalability (Architect, static only)

What breaks first at 10× today's data, or with several replicas?

1. **Replicas**: in-memory state that must be shared (counters, locks, caches that must agree);
   scheduled jobs that run on every replica; start-up work that races.
2. **Data growth**: tables that grow without bound; queries whose cost grows with table size rather
   than result size; deep offset pagination; counts over whole tables per request.
3. **Contention**: hot rows updated by every request; long transactions; lock ordering.
4. **Messaging**: consumers that are not idempotent (redelivery duplicates side effects); poison
   messages that block a partition; ordering assumed across partitions.
5. **Bulk**: bulk endpoints that call a downstream service once per item; no batch size limit.
