# Optional specialist tool provisioning

This directory is mounted read-only into the local worker at /opt/reverselens-tooling. It contains no third-party binaries by default.

Expected optional layouts:

- blutter/blutter: prebuilt Blutter executable (or reviewed offline dispatcher wrapper) matching the Dart runtime of the target APK. ReverseLens invokes only this executable directly; the upstream Python bootstrap is intentionally not run.
- ghidra/: unpacked Ghidra 12.2 distribution with support/analyzeHeadless.
- exodus-standalone/: reviewed Exodus Standalone checkout with exodus_analyze.py and its required dexdump dependency available on PATH.

Do not commit tool binaries, Dart SDKs, private APKs, API keys, MobSF reports or proprietary decompilation outputs. Keep the optional checkouts local or manage them through your own artifact/provisioning process.

Compose configures BLUTTER_EXECUTABLE, GHIDRA_HOME and EXODUS_ANALYZE to these paths. A missing optional tool results in an explicit failed tool execution with a useful configuration message; a runtime mismatch results in incompatible before the tool is invoked.

MobSF is not mounted here. Point MOBSF_URL to a separate private/self-hosted service reachable only on the internal backend network and provide MOBSF_API_KEY through an environment secret. Do not expose the MobSF service or worker network to untrusted public traffic.
