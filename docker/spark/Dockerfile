ARG SPARK_BASE=spark:4.1.4-scala2.13-java17-python3-ubuntu
FROM ${SPARK_BASE}

# PostgreSQL JDBC driver, pinned by version and checksum (ADR-006).
# The sha256 was computed from the downloaded file; Maven Central has no .sha256 for it.
ADD --chmod=0644 \
    --checksum=sha256:9776fca62dfc84f312d5c1aff9791f6f3cf56d518a8eca4a3a8dca7a95ef8881 \
    https://repo1.maven.org/maven2/org/postgresql/postgresql/42.7.15/postgresql-42.7.15.jar \
    /opt/spark/jars/postgresql-42.7.15.jar
 
# The Compose volume `lake` is mounted here. The base image runs as the user
# `spark` (uid 185), so that user must own the directory.
USER root
RUN mkdir -p /lake && chown 185:185 /lake
USER spark   