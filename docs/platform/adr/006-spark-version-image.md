# ADR-006: Spark version, Java and image (TASK-303)

Status: accepted for planning (2026-12-13); the exact digest is pinned after the pull

## Context
Checked 2026-12-13 on spark.apache.org: Spark 4.3.0 (30 Oct 2026), 4.2.1 and 4.1.4 (27 Oct 2026) and 3.5.10 (22 Nov 2026) are released. ADR-003 was written when Spark 4.2 was only a preview. The Delta Lake notes checked on 2026-12-10 list Delta 4.2.x and 4.3.x as compatible with Spark 4.0.x and 4.1.x; support for Spark 4.3 was not found.

## Decision
- Spark 4.1.4 (Scala 2.13) from the Docker Official Image `spark`, tag `4.1.4-scala2.13-java17-python3-ubuntu` (Java 17). PySpark comes with the image; it is not installed in the app image or on Windows.
- Stay on the 4.1 line until Delta compatibility with a newer Spark line is verified; reconsider at Stage 5.

## Why
- Delta compatibility with 4.1.x is documented; for 4.3 it is unknown.
- Official tags exist for both Java 17 and Java 21; a third-party compatibility table (DataFusion Comet) lists Spark 4.1 with Java 17/21. Delta 4.1+ needs Java 17+. Java 17 is the image's default alias; Java 21 was not tested.

## To verify when pulling (TASK-303)
- The pull from Iran, the image digest and size, `spark-submit --version` and `java -version` inside the image.
- A PostgreSQL JDBC driver that works with PostgreSQL 17, and how the jar gets into the image. Access to Maven Central from the VM is unknown.

## Limits
Not the newest Spark line. How long the 4.1 line gets fixes was not checked.


## Verified on 2026-12-13
- Pulling on the VM failed repeatedly (`connection reset by peer`, and a `502 Bad Gateway` from a mirror listed in `daemon.json`). The image was pulled on Windows (Docker Desktop, VPN) and moved with `docker save | gzip` (755 MB), `scp` and `docker load`.
- Registry digest: `spark@sha256:c6e54e1cbb929e9373c1420d2de9c0f62de778b0f3539cac4dc1e602e087b8ea`.
- The image ID and size differ between the two Docker engines (read from a screenshot: `41121da4...` and 2,668,619,539 bytes on docker-lab; `696fc4a5...` and 1,302,844,154 bytes on Windows), so they were not used as proof. The SHA-256 of the list of layer IDs is identical on both machines: `05de56f0f010ff6322b8af2aa2527846e80aea8ddf60befd6b819f2dd9d4aab5`.
- Inside the image: Spark 4.1.4, Scala 2.13.17, OpenJDK Temurin 17.0.21.1.
- PostgreSQL JDBC driver 42.7.15 (Maven Central, published 2026-11-23). The pgJDBC download page says PostgreSQL 8.4 or newer and Java 8 or newer; PostgreSQL 17 is not named, so the row-count test is the check.