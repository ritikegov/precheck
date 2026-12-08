# Precheck baseline rules (shipped in the plugin)

Precheck makes no assumptions about your company, framework or architecture. Rules come from the
repo under review, in this order of priority:

1. **The repo's written rules**: `CLAUDE.md`, `CONTRIBUTING.md`, `AGENTS.md`, ADRs, architecture docs,
   linter and formatter configs, and any such file in the changed module's folder.
2. **The patterns in the code next to the change**: how neighbouring classes and modules already do
   validation, errors, logging, data access, configuration, messaging and tests. New code should follow
   its neighbours.
3. **The general rules below**, only where 1 and 2 say nothing.

When you report a break, quote the rule and where it came from ("CLAUDE.md line 12", "neighbouring
code: OrderService.java", or "baseline").

## Structure
- Keep the layering the repo already uses (for example controller → service → repository). Business
  logic does not move into controllers, data-access code or mappers.
- Input validation happens where the repo already validates, and on every write path.
- A new solution to a problem the codebase already solves (HTTP client, error format, date handling,
  id generation, pagination, validation style) is a finding unless the change says why.

## Errors and logging
- Errors use the repo's existing error types and codes; no swallowed exceptions, no broad catch-alls that
  hide failures.
- Logs carry the identifiers needed to trace a request and never contain secrets or personal data.

## Data
- Queries pass values as parameters, never by building SQL or query strings from input.
- If the system is multi-tenant or multi-account (look for a tenant, organisation or account id on
  queries in neighbouring code), every new read, write, update and delete is scoped the same way.
- Sensitive data is stored and returned the way the repo already handles it (encryption, masking).

## Messaging and events (Kafka, RabbitMQ, SQS, pub/sub …)
- Topic or queue names come from configuration if the repo does so.
- Changing a payload that others consume stays backward compatible, or every consumer changes together.
- Consumers are safe when the same message arrives twice.

## Database migrations
- Add new migration files; never edit one that may already have run.
- Follow the repo's migration naming and tool (Flyway, Liquibase, Alembic, Prisma, Rails …).
- New columns are nullable or have a default, so old code and existing rows keep working.
- Every new search or filter column has an index if the table can grow.

## APIs
- Removing or renaming request or response fields, routes or enum values breaks existing callers.
- New endpoints follow the repo's authentication and permission pattern (see "Deployment context" in
  `formats.md`).

## Configuration
- New settings have safe defaults and can be overridden per environment the way existing settings are.
- No credentials, tokens, keys or production hosts in code or committed config.
