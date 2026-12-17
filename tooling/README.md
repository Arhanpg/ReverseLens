# Optional specialist tool provisioning

The standard API worker's `tooling/` mount remains read-only and contains no third-party binaries by default. For complete local APK batch analysis, prefer the dedicated `worker/Dockerfile.android-analysis` image.

That image pins:
- Ghidra 12.2 archive and SHA-256, with JDK 25.
- Blutter source at commit `4a60ac648bf448c5a7596437243bcd0b9376fdf0`.
- APKEditor 1.4.9 JAR checksum, JADX 1.5.7 and Apktool 3.0.3 checksums.

Blutter may download/build a matching Dart runtime the first time an APK with a new Flutter runtime version is analyzed. The Compose profile persists `/opt/blutter/bin` in a named volume. First-use runtime builds require permitted network access; an offline environment must preload the matching runtime.

For host-side provisioning, run `bash scripts/provision_android_engines.sh`, install JDK 25, then set `GHIDRA_HOME=tooling/ghidra`, `BLUTTER_HOME=tooling/blutter` and `BLUTTER_PYTHON=tooling/blutter/.venv/bin/python`.

MobSF remains a separately configured private/self-hosted service. Exodus Standalone remains a separately provisioned checkout with its dexdump dependency. Do not commit binaries, Dart SDKs, private APKs, credentials or proprietary decompilation output.
