# Authentication and roles

JobRadar uses short-lived **JWT access tokens** plus a long-lived **refresh token in an HttpOnly cookie**, so a user stays logged in on one browser for up to 30 days after their last visit without the app ever storing their password.

## Registering and logging in

- `POST /auth/register` takes an email and a password (8-128 characters). Emails are stored normalized; a second account with the same email gets **409**. New accounts get the `user` role.
- `POST /auth/login` takes an OAuth2 password form (`username` = email, `password`). It returns `{"access_token": "...", "token_type": "bearer"}` and sets the refresh cookie. Wrong credentials give **401**.
- `GET /auth/me` returns the logged-in user, with the role name (`user` or `admin`).

Passwords are hashed with **Argon2** (`pwdlib`, `core/hashing.py`). The hash never leaves the server, because no response schema has a password field.

## Access tokens

The access token is a JWT signed with `JWT_SECRET_KEY` (`HS256`) whose subject is the user id. It lasts `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` (30). Every protected endpoint reads it from `Authorization: Bearer <token>` through the `CurrentUser` dependency, which answers **401** for a missing, invalid or expired token, or a deleted user.

## Staying logged in: refresh tokens

| Step | What happens |
|---|---|
| Login | The server creates a random refresh token, stores its **SHA-256 hash** in `refresh_tokens`, and sets it as the `jobradar_refresh` cookie (HttpOnly, `SameSite=Lax`, `Secure` when `REFRESH_COOKIE_SECURE=true`) |
| Access token expires | The frontend gets 401, calls `POST /auth/refresh` once, and retries the request with the new access token |
| Refresh | The old refresh token is revoked and a new one is set (**rotation**); the cookie's lifetime starts again |
| Reuse | If an already-used token comes back, it was probably stolen, so **every** refresh token of that user is revoked |
| Logout | `POST /auth/logout` revokes the token and clears the cookie; it works even with an expired access token |

Because the cookie is HttpOnly, JavaScript (and so an XSS bug) can't read it. The frontend makes sure several requests that fail at the same moment share **one** refresh call, because each refresh token works only once.

## Roles

There are two roles, stored in the `roles` table: `user` and `admin`.

- Admin routes use the `require_role('admin')` dependency (or `CurrentAdmin`) and answer **403** to normal users. The whole `/admin` router is protected this way.
- An admin can promote or demote other users (`PATCH /admin/users/{id}/role`) but not change their own role or delete their own account (**409**), so the app can't lose its last admin by accident.
- The first admin is set directly in the database; see [Getting started](Getting-started.md#5-make-yourself-an-admin).
- The frontend shows the Admin section of the sidebar only to admins, but the backend is what enforces it.
