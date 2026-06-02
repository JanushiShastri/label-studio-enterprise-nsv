# Dashboard frontend

This package ships a self-contained dashboard SPA at
`/enterprise/dashboard/<project_id>/`, plus a small inject.js that
adds a floating "⚙ Workflow" button to Label Studio's project pages.

## Why this design instead of forking LS's React app

The straight-forward "add panels into LS's project view" approach
would mean forking `label-studio/web/` (their React + TypeScript +
MobX + Webpack pipeline) and merging upstream changes by hand on
every release. For a clinical/regulated deployment that's expensive
and bug-prone — every LS upstream release is a merge-conflict
landmine waiting to explode.

This package chooses a different trade-off:

- **Decoupled SPA**, served from Django at its own URL path, that
  talks to `/api/enterprise/...`.
- **Tiny inject.js** that adds a fixed-position button to LS pages
  without touching their React tree. The button is outside their
  component hierarchy, so React rerenders can't clobber it.
- **No build step**. The SPA loads React + htm + Tailwind from CDN
  and is one `dashboard.js` file. Edit in place; refresh browser.

Cost: the dashboard is a separate page, not a panel embedded in LS's
project view. A click to open it; not a worse experience than an
"Admin" tab in LS's own header would have been, and dramatically
less maintenance.

## What's in dashboard.js

| Tab | What it does |
|---|---|
| Overview | Project metadata + progress + member counts |
| Members | List, add, edit role, set/clear annotation cap, pause/unpause, remove |
| Workflow | Edit ProjectWorkflowSettings — overlap, review requirement, auto-pause threshold |
| Assignments | List task assignments + bulk-assign N tasks to M users |
| Agreement | Compute Cohen's / Fleiss' / span IoU; tunable IoU threshold; interpretation badges |
| Comments | List/filter project comments by parent_kind + parent_id; post new; resolve |
| History | Look up an annotation by ID, see its full snapshot timeline |
| Audit | Filter by action / actor / time range, paginated, payload viewer |
| Workspaces | List + create + manage members + link projects |

All panels are React functional components in
`enterprise_features/static/enterprise_features/dashboard.js`.
Components are inline in one file — no fancy abstractions, but
clearly sectioned with banner comments. Around 1000 lines total.

## How inject.js works

```
LS base.html → loads inject.js (added by patch script)
inject.js   → on every page navigation, checks URL pattern
            → if /projects/<id>... is current, adds a fixed button
            → button links to /enterprise/dashboard/<id>/
```

Implementation notes:

- Hooks `history.pushState` and `history.replaceState` so SPA
  navigation triggers a re-check.
- Falls back to a 2-second `setInterval` if React rerenders manage
  to remove the button.
- Removes the button when the user navigates away from a project page.

Style is inline (`#ls-enterprise-fab` selector in `dashboard.css`);
no Tailwind needed since the FAB is one element.

## Authentication

Dashboard view requires Django login (`@login_required`) and a
`ProjectMembership` row for the project (or org-admin). The SPA
itself uses session cookies + CSRF token (read from
`document.cookie` and sent in the `X-CSRFToken` header) for all
write operations.

## Customisation

### Use your own corporate styling

Tailwind via CDN supports arbitrary classes. Edit
`dashboard.css` to add custom variables; or replace the CDN
`<script src="https://cdn.tailwindcss.com">` with a local
precompiled stylesheet for production hardening.

### Add a panel

1. Add a new component function in `dashboard.js` next to the
   existing panels.
2. Add an entry to the `tabs` array in the `App` component.

### Replace the floating button with a header inject

If you want the button to appear *inside* LS's header rather than
floating, the most robust path is to write a `MutationObserver` in
`inject.js` that watches for the header element's appearance, and
appends a child to it. Be aware: when LS upgrades and renames their
header CSS class, the selector breaks silently. Test on every
upgrade.

### Build with a real bundler

If the no-build htm approach feels too lightweight for your team,
the components in `dashboard.js` are ordinary React JSX-equivalent
code. Set up Vite, change `html\`...\`` literals to JSX, and ship
a precompiled bundle. The component tree is unchanged.

## Known limits

- **No live updates.** Audit log, comments, etc. don't push — refresh
  to see new entries. Adding websocket support would require
  django-channels and a Redis dependency. See
  `docs/WHAT_IS_NOT_IMPLEMENTED.md`.
- **User picker is a numeric ID input.** The "Add member" modal
  takes a Django user ID rather than searching users by email. Wiring
  in an autocomplete needs a `/api/users/?search=` endpoint, which LS
  has but isn't documented as stable. Easy follow-up if you need it.
- **Comments are not threaded.** The model supports it (a `parent_id`
  could point at another Comment), but the UI lists them flat by
  `(parent_kind, parent_id)`.
- **Mobile layout not tested.** The dashboard works on a phone but
  was designed for a 1280px+ workspace.
