# Web Application Testing Profiles

Desktop applications and web applications are separate ReverseLens target types (`desktop_application` vs `web_url` / `web_bundle`). Do **not** use Windows UI Automation tools as replacements for Playwright on web apps.

## Supported Web Engines

Where configured in the Playwright/Web Lab worker:
- **Playwright** — DOM structure, accessible elements, routes, forms, menus, client-side navigation, console logs, request/response metadata, screenshots, performance metrics, and opt-in redacted HAR.
- **Wappalyzergo** — technology fingerprinting from captured assets.
- **Webcrack / Wakaru / Oxc** — offline JavaScript bundle reconstruction and AST analysis of captured frontend assets only.
- **Retire.js** — known vulnerable library indicator checks on captured client-side scripts.

> Frontend bundle capture and reconstruction do **not** recover server-side source code.

## Web Testing Profiles

| ID | Target | Execution Mode | Primary Checks | Safety Boundaries |
|---|---|---|---|---|
| `WEB-001` | Conduit Mini fixture (included in repo) | Automated local lab (`compose`) | DOM, routes, forms, lazy bundles, console logs, redacted HAR, cancellation | Local synthetic fixture only |
| `WEB-002` | Local React/Vite sample app | Local operator lab | SPA routes, dynamic chunks, canvas presence, screenshots, network metadata | Localhost only; synthetic data |
| `WEB-003` | Local Electron renderer test app | Dual mode: Playwright (renderer) + WinApp CLI (desktop window) | Renderer DOM/JS plus native window/menu UIA tree | Only when renderer intentionally exposes documented debugging port |
| `WEB-004` | Operator-owned staging website | Authorized target (`scope` required) | Host/path allowlist, request cap, DOM, routes, JS bundles, console/network metadata | Explicit authorization record + expiry required |
| `WEB-005` | Canva Web | Manual operator-assisted session | Visible editor UI, menus, accessibility, client-side bundles | Operator signs in manually; no private user content; no purchase/subscription automation; stay inside authorized account scope |
| `WEB-006` | CapCut Web | Manual operator-assisted session | Visible web timeline UI, menus, accessibility, client-side assets | Operator signs in manually; disposable project only; no cloud upload of private media; no access-control bypass |

## Scope Rules for External Web Apps

For `Canva Web` and `CapCut Web`:
- Keep the human operator in full control of authentication.
- Inspect only authorized sessions and visible application behavior.
- Do not harvest private content belonging to other users.
- Do not automate purchases, subscriptions, publishing, or account modifications.
- Do not bypass DRM, rate limits, or access controls.
