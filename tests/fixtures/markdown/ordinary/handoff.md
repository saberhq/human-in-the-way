# Hand-off: sensor download, T1

Taken by `e5f6a7b8` on 2026-03-12.

## The thread in plain words

The download script stopped at midnight because the vendor's address changed. It now reads the new address from
the settings file.

## Start here

Read [the plan](notes/plan.md#Next-step) first, then tasks/T12.md.

## Decisions

> We keep the old address as a fallback.
> It costs nothing and the vendor may switch back.

## Pointers

- `handoffs/2026-03-11-t1-sensor-download.md`
- https://example.org/vendor/api_docs
- [the vendor's page](https://example.org/vendor "Vendor")
