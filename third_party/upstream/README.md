# Official upstream source checkouts

This directory is the home for **pinned Git submodules** of upstream projects that ReverseLens studies or integrates with. The source remains in its original repository and retains its own license, notices, history, and contribution rules.

The submodules are deliberately shallow and are not downloaded by a normal clone. This keeps the ReverseLens checkout manageable and lets contributors fetch only what they are working on.

## List all pinned sources

From the repository root:

```bash
python -m reverselens_desktop.upstream_sources list
```

The desktop runner must be installed first; see `desktop-runner/README.md`.

## Fetch one project

```bash
git submodule update --init --depth 1 -- third_party/upstream/blender
```

Or use the helper (from a Python environment with the desktop runner installed):

```bash
python -m reverselens_desktop.upstream_sources init blender
```

Replace `blender` with `openshot-qt`, `shotcut`, `vscode`, `ffmpeg`, `mlt`, or `opentimelineio`. To fetch every submodule intentionally, use `init --all`.

## Verify the pinned checkouts

```bash
python -m reverselens_desktop.upstream_sources verify
```

A source is `verified` only when the submodule is initialized at the exact commit recorded in `sources.yaml`, its `.gitmodules` URL matches the registry, and its tracked worktree is clean. An uninitialized submodule is reported as such; it is not silently treated as a successful checkout.

## Important boundaries

- These are official upstream repositories, not decompiler output.
- Do not copy upstream files into ReverseLens application packages or relicense them under the ReverseLens license.
- Review each project's current license and notices before building, modifying, redistributing, or combining it with other components.
- Build prerequisites and optional assets (including Git LFS objects) are project-specific. A successful submodule checkout does not mean the upstream application has been built.
- Make changes in a fork or a dedicated upstream contribution workflow; do not commit local experiments directly inside a pinned submodule from ReverseLens.
