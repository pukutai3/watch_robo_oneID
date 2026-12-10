import argparse
import json
import os
from pathlib import Path
import subprocess

from watch_robo_one import (
    BASE_URL,
    DEFAULT_TIMEOUT,
    RobotPage,
    fetch_latest_robot_id,
    scan_for_new_pages,
)


STATE_FILE = Path("x_state.json")
X_POST_URL = "https://api.x.com/2/tweets"


def format_post(page: RobotPage) -> str:
    def label(value: str) -> str:
        value = " ".join(value.split()).replace("@", "＠")
        return (value if len(value) <= 40 else value[:39] + "…") or "未記載"

    return (
        f"ROBO-ONE 新規ロボットガレージ #{page.robot_id}\n"
        f"ロボット名：{label(page.name)}\n"
        f"チーム名：{label(page.team_name)}\n"
        f"{BASE_URL.format(robot_id=page.robot_id)}"
    )


def make_sender():
    import requests
    from requests_oauthlib import OAuth1

    names = ("X_API_KEY", "X_API_KEY_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_TOKEN_SECRET")
    credentials = [os.environ.get(name, "").strip() for name in names]
    if not all(credentials):
        raise RuntimeError("X posting requires all four X credentials")
    auth = OAuth1(*credentials)

    def send(text: str, timeout: int) -> str:
        try:
            response = requests.post(
                X_POST_URL,
                json={"text": text},
                auth=auth,
                timeout=timeout,
                allow_redirects=False,
            )
        except requests.RequestException:
            raise RuntimeError("X request failed; delivery was not confirmed") from None
        if response.status_code != 201:
            raise RuntimeError(f"X returned HTTP {response.status_code}")
        try:
            post_id = response.json()["data"]["id"]
        except (ValueError, KeyError, TypeError):
            raise RuntimeError("X response contained no usable post ID") from None
        if not isinstance(post_id, str) or not post_id.isascii() or not post_id.isdecimal():
            raise RuntimeError("X response contained no usable post ID")
        return post_id

    return send


def checkpoint(state: dict, branch: str) -> None:
    STATE_FILE.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    subprocess.run(["git", "add", "--", str(STATE_FILE)], check=True)
    subprocess.run(
        ["git", "commit", "-m", "Update ROBO-ONE X posting state", "--", str(STATE_FILE)],
        check=True,
    )
    # Do not rebase a reservation. A competing writer may already have sent it.
    push = subprocess.run(
        ["git", "push", "--porcelain", "origin", f"HEAD:refs/heads/{branch}"],
        check=True,
        capture_output=True,
        text=True,
    )
    if not any(line.startswith(" \t") for line in push.stdout.splitlines()):
        raise RuntimeError("X state push did not advance the branch")


def run(*, publish: bool, since_id: int | None = None) -> None:
    branch = os.environ.get("GITHUB_REF_NAME", "")
    if publish and (os.environ.get("GITHUB_ACTIONS") != "true" or not branch):
        raise RuntimeError("Use the GitHub Actions workflow to publish")

    state = None
    if STATE_FILE.exists():
        state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        if type(state.get("last_seen_id")) is not int or state["last_seen_id"] < 1:
            raise RuntimeError("Invalid X posting state")
        pending_id = state.get("pending_id")
        if publish and pending_id is not None:
            raise RuntimeError(f"X delivery for Robot ID {pending_id} needs reconciliation")

    timeout = int(os.environ.get("REQUEST_TIMEOUT", DEFAULT_TIMEOUT))
    latest_id = fetch_latest_robot_id(timeout)
    if state is None and since_id is None:
        if publish:
            make_sender()  # Validate configuration before fixing the starting ID.
            checkpoint({"last_seen_id": latest_id}, branch)
        print(f"X starting ID: {latest_id}. No posts sent.")
        return

    start_id = state["last_seen_id"] if since_id is None else since_id
    pages = scan_for_new_pages(start_id, latest_id, timeout)
    if not publish:
        for page in pages:
            print(format_post(page), end="\n\n")
        print(f"Previewed {len(pages)} X post(s). No posts sent.")
        return

    if not pages:
        print(f"No new X posts after Robot ID {start_id}.")
        return

    send = make_sender()
    for page in pages:
        text = format_post(page)
        state["pending_id"] = page.robot_id
        checkpoint(state, branch)
        post_id = send(text, timeout)
        state["last_seen_id"] = page.robot_id
        state["last_post_id"] = post_id
        del state["pending_id"]
        checkpoint(state, branch)
        print(f"Robot ID {page.robot_id}: https://x.com/i/web/status/{post_id}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Preview or publish ROBO-ONE updates on X")
    parser.add_argument("--publish", action="store_true", help="Enable posting in GitHub Actions")
    parser.add_argument("--since-id", type=int, help="Preview IDs after this Robot ID")
    args = parser.parse_args()
    if args.since_id is not None and (args.publish or args.since_id < 1):
        parser.error("--since-id requires preview mode and a positive Robot ID")
    run(publish=args.publish, since_id=args.since_id)


if __name__ == "__main__":
    main()
