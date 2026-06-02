# SSO via oauth2-proxy

The cleanest way to add SSO to this stack is to put oauth2-proxy in
front of Label Studio as a reverse proxy. Your IdP (Okta, Azure AD,
Auth0, Keycloak, Google Workspace, etc.) authenticates the user;
oauth2-proxy attaches headers identifying the user to the request;
Label Studio's existing user records line up with those identities.

This pattern wins over `django-allauth` + `djangosaml2` for clinical
deployments because:

- The auth surface lives outside Django. A Django CVE doesn't
  immediately become an auth bypass.
- One pattern works for OIDC, SAML (via dex or keycloak in front),
  and Google Workspace.
- Audit-log integration is automatic — when oauth2-proxy hands a
  request through, Django sees a normal authenticated session and
  the existing `_on_login` handler in `signals.py` writes the audit
  row.

## Topology

```
  user ──https──> oauth2-proxy ──http──> label-studio
                       │
                       └── OIDC ──> your IdP
```

oauth2-proxy:

- Terminates TLS (or sits behind your existing TLS terminator).
- Redirects unauthenticated users to your IdP.
- On success, sets a session cookie and forwards requests with
  identity headers (`X-Forwarded-User`, `X-Forwarded-Email`).

Label Studio is configured to trust those headers via Django's
`RemoteUserBackend`.

## docker-compose example

Add this alongside the existing `docker-compose.yml`:

```yaml
services:
  oauth2-proxy:
    image: quay.io/oauth2-proxy/oauth2-proxy:v7.6.0
    command:
      - --provider=oidc
      - --oidc-issuer-url=https://your-idp.example.com/
      - --client-id=label-studio
      - --client-secret=${OAUTH_CLIENT_SECRET}
      - --redirect-url=https://ls.example.com/oauth2/callback
      - --upstream=http://label-studio:8080
      - --cookie-secret=${OAUTH_COOKIE_SECRET}   # 32 random bytes, base64
      - --cookie-secure=true
      - --email-domain=your-org.example.com
      - --pass-user-headers=true
      - --pass-access-token=false
      - --set-xauthrequest=true
      - --skip-provider-button=true
      - --reverse-proxy=true
      - --http-address=0.0.0.0:4180
    ports:
      - "443:4180"   # behind a real TLS terminator in production
    depends_on:
      - label-studio

  label-studio:
    # ... existing config ...
    environment:
      # Tell Django to trust the X-Forwarded-User header.
      DJANGO_AUTH_BACKEND: "django.contrib.auth.backends.RemoteUserBackend"
      USE_X_FORWARDED_HOST: "true"
    # remove the public port mapping; only oauth2-proxy talks to it
    expose:
      - "8080"
```

`OAUTH_CLIENT_SECRET` and `OAUTH_COOKIE_SECRET` go in `.env`. The
cookie secret must be exactly 16, 24, or 32 bytes when decoded:

```bash
python -c "import secrets,base64; print(base64.b64encode(secrets.token_bytes(32)).decode())"
```

## Django settings

Add to your patched Label Studio's settings (`apply-enterprise-patch.sh`
already copies the app — you can extend the patch script or set these
via env vars).

In `label_studio/core/settings/base.py`, append:

```python
# RemoteUserBackend: trust the upstream proxy's identity headers.
AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.RemoteUserBackend",
] + AUTHENTICATION_BACKENDS

# Wire RemoteUserMiddleware in *after* AuthenticationMiddleware.
MIDDLEWARE = [
    *MIDDLEWARE,
    "django.contrib.auth.middleware.RemoteUserMiddleware",
]
```

For the email-rather-than-username case (which is what oauth2-proxy
sends by default), use a small custom middleware instead:

```python
# enterprise_features/middleware.py  (extend the file the patch creates)
from django.contrib.auth.middleware import RemoteUserMiddleware

class EmailHeaderRemoteUserMiddleware(RemoteUserMiddleware):
    header = "HTTP_X_FORWARDED_EMAIL"
```

Then reference `enterprise_features.middleware.EmailHeaderRemoteUserMiddleware`
in `MIDDLEWARE` instead of the default.

## User provisioning

`RemoteUserBackend` auto-creates a Django user the first time a
new email shows up. That user starts with no organization and no
project memberships — they can log in but they can't see anything.

Two common approaches:

**Approach A — manual onboarding.** A workspace admin adds them via
`/api/enterprise/workspaces/<id>/members/` and assigns project
roles via `/api/enterprise/projects/<pid>/members/`. Audit log
captures the assignment.

**Approach B — group-driven auto-provisioning.** If your IdP
forwards group memberships in a header (oauth2-proxy can do this with
`--pass-authorization-header`), write a small post-login signal that
maps IdP groups to project memberships. Sketch:

```python
from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver

@receiver(user_logged_in)
def sync_groups_from_idp(sender, user, request, **kwargs):
    groups_header = request.META.get("HTTP_X_FORWARDED_GROUPS", "")
    groups = {g.strip() for g in groups_header.split(",") if g.strip()}
    # Map "ls-project-3-annotator" group → ProjectMembership row.
    # ... your logic here
```

Group-driven provisioning is convenient but has a sharp edge:
losing access requires the IdP to remove the group AND the next
login to actually run. For HIPAA, also run a daily reconciliation
job that compares IdP group state to membership state.

## Audit log integration

Already done. The existing `_on_login` and `_on_logout` handlers in
`signals.py` write `auth.login` / `auth.logout` audit events
regardless of how the authentication happened. After enabling
oauth2-proxy you'll see those events with the `ip_address` field
populated from `X-Forwarded-For`.

## What this does NOT cover

- **MFA enforcement.** That's the IdP's job; oauth2-proxy just
  honours whatever the IdP says.
- **Session revocation.** oauth2-proxy sessions live for the cookie
  lifetime (default 7 days); to force logout, restart oauth2-proxy
  with a new `--cookie-secret`. For finer control, set
  `--cookie-refresh=1h` and have oauth2-proxy re-validate the token
  hourly.
- **Per-project role assignment.** SSO authenticates; it doesn't
  authorize. Use the membership API to grant roles.
