# ADR-004: Object storage for the lake (D3)

Status: accepted (2026-12-10)

## Context
The initial plan used MinIO. Checked 2026-12-10: the MinIO community edition was archived upstream in February 2026, it is distributed as source only, and the official Docker images are no longer published. Images found on Docker Hub are unofficial and cannot be verified from here.

## Decision
1. Start with a plain local volume. Spark jobs read and write under a configurable `LAKE_URI` (`file:///...` or `s3a://...`), so no extra service is needed for bronze and silver.
2. Later (TASK-304b), add an S3-compatible store under the Compose profile `lake`, SeaweedFS as the first candidate, only if the image can be pulled and an S3A read/write test passes. The same jobs then run by changing `LAKE_URI`.

## Alternatives seen (not tested)
- SeaweedFS: Apache 2.0, described as the closest MinIO drop-in; one source calls its 1.0.0-rc.6 suitable for dev and CI, not yet battle-tested.
- Garage: manual bucket and key setup.
- RustFS: Apache 2.0; one example used an alpha tag.

## To verify before use
- Image pull from Iran and image digest.
- Hadoop-aws jar version matching the Hadoop build of the chosen Spark.
- S3A path-style access and credentials via env, never in Git.

## Limits
A local S3-compatible store on one VM shows the S3A interface, not cloud durability or scale.