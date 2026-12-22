# 0004: Local Kafka, Valkey and Postgres

Status: accepted, 2026-12-23

## Decision

- **One Kafka broker, without ZooKeeper (STR-7).** It is also its own controller. One broker cannot survive losing its disk: every event not copied elsewhere is gone. While it is down, nobody can write or read.
- **SASL/PLAIN for Kafka logins.** The official image does not create SCRAM users when it formats its storage. PLAIN sends passwords unencrypted and the broker keeps them in a readable file. That is acceptable only because the network is local and internal, and the passwords are random and used nowhere else. A broker reached over any other network needs TLS.
- **No published ports.** An open port on a laptop can be reached by anything on that laptop, and often by the local network. The Compose network is `internal`, so containers have no route out either. Tests therefore run in a container on that network. This computer itself can still reach a container by its address, so the logins matter too.
- **One login for each service, and nothing allowed by default (SEC-23, SEC-25).** Kafka's `admin` is the only super user. The broker and `kafka-init` use it, and the application never does.
- **Versions match the hosts.** [Neon](https://neon.com/docs/reference/compatibility) uses Postgres 18 for new projects, and [Render](https://render.com/docs/key-value) runs Valkey 8. Dependabot does not propose a new major version of either.
- **Passwords are files, not environment variables.** `make secrets` creates them in `.secrets/`. Each container is given only the files it needs.
- **Valkey's passwords are hashed with plain SHA-256.** Its ACL file [supports no other hash](https://valkey.io/topics/acl/). A fast hash is acceptable here only because each password is 256 random bits, so guessing is not possible. It would not be acceptable for passwords that people choose. The app itself has no passwords (SEC-9).

## What three brokers would change

- Each event would be on three disks. With `min.insync.replicas=2` and `acks=all`, a write is confirmed only once two brokers have it.
- One broker could fail with no confirmed event lost, and writing and reading would go on.
- Three controllers would keep a majority when one fails.
- It would need about three times the memory and disk, and TLS between machines. On one laptop, three brokers still share one disk, so they would add cost and little safety.

## Consequences

- `decisions.v1` and `labels.v1` have 6 partitions, which is an assumption about future load. Adding partitions later moves cards to other partitions and breaks their order.
- Kafka keeps events for 31 days, because STR-6 rebuilds Valkey from the last 30.
- Valkey's `api` login can use only `tw:` keys, but `SCAN` and `RANDOMKEY` could show it the names of other keys. Today no other login can write any.
- `kafka-init` only adds rules. After removing one from the script, run `make reset`.
- Postgres reads its passwords only when its volume is empty. After replacing `.secrets/`, run `make reset`.
- The files in `.secrets/` are readable by all, because containers run as other users. The folder's 0700 mode keeps other users of the computer out.
- The integration tests leave small events in `decisions.v1`, because no application login may delete them. Run `make reset` to clear them.
- `python` and `uv` in the test image are pinned separately from CI's `setup-uv`. Raise both `uv` pins together.
