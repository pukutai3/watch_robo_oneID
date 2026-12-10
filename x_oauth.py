import os
from urllib.parse import quote


TOKEN_URL = "https://api.x.com/2/oauth2/token"
ACCOUNT_URL = "https://api.x.com/2/users/me"
POST_URL = "https://api.x.com/2/tweets"
ENVIRONMENT = "x-posting"
ACCOUNT = "roboone_garage"


def refresh_access_token(timeout: int) -> str:
    import requests
    from nacl import encoding, public

    repository = os.environ["GITHUB_REPOSITORY"]
    owner, name = repository.split("/")
    secrets_url = (
        f"https://api.github.com/repos/{quote(owner, safe='')}/{quote(name, safe='')}"
        f"/environments/{ENVIRONMENT}/secrets"
    )
    github_headers = {
        "Authorization": f"Bearer {os.environ['X_SECRET_STORE_TOKEN']}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }

    # Check access to the environment key before consuming a single-use token.
    key = request_json(
        requests, "GET", f"{secrets_url}/public-key", "GitHub environment key",
        timeout, headers=github_headers,
    )
    try:
        key_id = key["key_id"]
        box = public.SealedBox(public.PublicKey(key["key"], encoding.Base64Encoder()))
    except (KeyError, TypeError, ValueError):
        raise RuntimeError("GitHub returned an invalid environment key") from None
    if not isinstance(key_id, str) or not key_id:
        raise RuntimeError("GitHub returned an invalid environment key ID")

    tokens = request_json(
        requests, "POST", TOKEN_URL, "X token refresh", timeout,
        auth=(os.environ["X_CLIENT_ID"], os.environ["X_CLIENT_SECRET"]),
        data={
            "grant_type": "refresh_token",
            "refresh_token": os.environ["X_REFRESH_TOKEN"],
        },
    )
    refresh_token = tokens.get("refresh_token")
    if not isinstance(refresh_token, str) or not refresh_token:
        raise RuntimeError("X returned no replacement refresh token")
    encrypted = box.encrypt(refresh_token.encode("utf-8"), encoder=encoding.Base64Encoder)
    secret = {"encrypted_value": encrypted.decode("ascii"), "key_id": key_id}

    # Retry saving the same ciphertext, never the single-use X refresh request.
    for _ in range(3):
        try:
            result = requests.put(
                f"{secrets_url}/X_REFRESH_TOKEN", json=secret, headers=github_headers,
                timeout=timeout, allow_redirects=False,
            )
        except requests.RequestException:
            continue
        if result.status_code in (201, 204):
            break
        if result.status_code < 500 and result.status_code != 429:
            raise RuntimeError(f"Could not save the new X refresh token (GitHub HTTP {result.status_code})")
    else:
        raise RuntimeError("Could not save the new X refresh token; X posting was stopped")

    access_token = tokens.get("access_token")
    if not isinstance(access_token, str) or not access_token:
        raise RuntimeError("X did not return an access token")
    return access_token


def request_json(client, method: str, url: str, operation: str, timeout: int, *, status=200, **kwargs):
    try:
        response = client.request(method, url, timeout=timeout, allow_redirects=False, **kwargs)
    except client.RequestException:
        raise RuntimeError(f"{operation} failed; response was not confirmed") from None
    if response.status_code != status:
        raise RuntimeError(f"{operation} returned HTTP {response.status_code}")
    try:
        payload = response.json()
    except ValueError:
        raise RuntimeError(f"{operation} returned invalid JSON") from None
    if not isinstance(payload, dict):
        raise RuntimeError(f"{operation} returned an invalid response")
    return payload


def make_sender(timeout: int):
    import requests

    headers = {"Authorization": f"Bearer {refresh_access_token(timeout)}"}
    account = request_json(requests, "GET", ACCOUNT_URL, "X account lookup", timeout, headers=headers)
    data = account.get("data")
    if not isinstance(data, dict) or str(data.get("username", "")).lower() != ACCOUNT:
        raise RuntimeError(f"X authorization does not belong to @{ACCOUNT}")

    def send(text: str, timeout: int) -> str:
        result = request_json(
            requests, "POST", POST_URL, "X posting", timeout,
            status=201, json={"text": text}, headers=headers,
        )
        data = result.get("data")
        post_id = data.get("id") if isinstance(data, dict) else None
        if not isinstance(post_id, str) or not post_id.isascii() or not post_id.isdecimal():
            raise RuntimeError("X response contained no usable post ID")
        return post_id

    return send
