# Phase 6 deployment and operations

## Environment preparation

Copy .env.example to .env and replace the database and worker secrets with independent random values. The web-capture profile also requires a unique REVERSE_LENS_EGRESS_PROXY_TOKEN of at least 32 characters. Do not reuse a database password as a worker/proxy token.

## Default local stack

~~~bash
docker compose up --build
~~~

Static Android analysis workers are isolated on the internal backend network and do not have public Internet egress.

## Optional public browser capture

~~~bash
docker compose --profile web-capture up --build
~~~

The browser worker and egress proxy are on separate networks. The browser worker has internal backend/capture-network access but no public-egress attachment. Only the restricted proxy joins the public-egress bridge. The proxy requires a secret, accepts authenticated HTTPS CONNECT on port 443 only, and rejects non-global DNS answers. Public target registration still requires explicit authorization and exact host/path/port scope.

This is a local Compose topology, not a production firewall product. For production, enforce outbound deny rules at the host/cloud firewall and allow public egress only from the proxy. Explicitly block private, loopback, link-local, multicast, reserved and metadata-service ranges. Test the rule set from the actual deployment host.

## Resource ceilings

Tune quota environment variables in .env:
- REVERSE_LENS_MAX_STORED_UPLOAD_BYTES
- REVERSE_LENS_MAX_ACTIVE_EXECUTIONS
- REVERSE_LENS_MAX_ACTIVE_PER_TARGET
- REVERSE_LENS_MAX_ENGINES_PER_RUN
- REVERSE_LENS_MAX_ACTIVE_WEB_CAPTURES_PER_TARGET

The worker resource wrapper also has these optional ceilings:
- REVERSE_LENS_MAX_CAPTURE_BYTES (stdout/stderr excerpt, per stream);
- REVERSE_LENS_MAX_FILE_BYTES (per child-created file);
- REVERSE_LENS_MAX_OPEN_FILES;
- REVERSE_LENS_MAX_PROCESSES.

Docker cgroup memory/CPU/PID limits remain the authoritative container aggregate limits. Do not increase all limits simultaneously on a memory-constrained machine.

## Retention, backups and deletion

Retention is disabled by default. Enable REVERSE_LENS_RETENTION_ENABLED only after confirming backup/restore, privacy and retention requirements. The cleanup job purges terminal run/capture records and workspace folders after configured days. Keep database/workspace backups on a separately reviewed lifecycle. Verify manual DELETE behavior on disposable data before use.

## Isolation recommendation

For unknown or actively malicious APKs, run the worker in a disposable VM with a patched guest OS, no sensitive host directories, no Docker socket, no credentials and tightly controlled network interfaces. Docker capability dropping and no-new-privileges reduce risk but are not a VM boundary.
