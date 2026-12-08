# Checklist: Coding standards (Architect)

The repo's written rules come first, then `baseline-rules.md`, then the patterns of neighbouring
code. General good practice only where it affects correctness or the next person's ability to change
the code safely, never taste. No style nitpicks a linter or formatter would catch.

1. **Project rules**: turn each written rule into a check against the diff; quote the rule when broken.
2. **Structure and layering**: business logic in controllers, repositories or mappers; very long
   methods mixing orchestration and detail; calls that bypass a module's public interface.
3. **Consistency**: new code solving an existing problem differently (a second HTTP client, error
   format, date handling, id generation, pagination or validation style); naming and API shape that
   don't match neighbouring endpoints; shared library features re-implemented locally.
4. **Error handling and logging**: exception types and error codes off-convention; logs at the wrong
   level, missing identifiers, or noisy logs in loops.
5. **Types and nulls**: primitives where "absent" is valid; money in floating point; magic numbers.
6. **Dead and duplicated code**: unused methods, constants, config keys; copy-pasted blocks.
7. **Tests**: new behaviour without tests (QA covers generation; note it here only if the repo
   requires tests with every change).

Most standards findings are Low. Raise to Medium when the break will clearly cause a bug. Group many
small ones into one finding per pattern.
