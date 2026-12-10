# ROBO-ONE 新規ロボット通知

[![Watch ROBO-ONE garage](https://github.com/pukutai3/watch_robo_oneID/actions/workflows/watch.yml/badge.svg)](https://github.com/pukutai3/watch_robo_oneID/actions/workflows/watch.yml)

ROBO-ONE公式サイトを定期確認し、新しいロボットガレージが公開されたらDiscordへ通知するウォッチャーです。GitHub Actionsだけで運用でき、専用サーバーは不要です。

| 項目 | 内容 |
| --- | --- |
| 監視対象 | [ROBO-ONE ロボット検索](https://www.robo-one.com/rankings/search/) |
| 通知先 | Discord Webhook、または任意のWebhook |
| 実行方法 | GitHub Actions（10分おきの設定）またはローカル実行 |
| 状態管理 | 最後に通知したRobot IDを `state.json` に保存 |

> [!IMPORTANT]
> GitHub Actionsの定期実行は遅延・欠落する場合があります。正確な10分間隔が必要な用途では、常駐環境または実行保証のある外部スケジューラを使用してください。

## 動作の流れ

```mermaid
flowchart TD
    A["ROBO-ONE検索一覧"] --> B["最新Robot IDを取得"]
    B --> C{"新規ページがある?"}
    C -- いいえ --> D["終了"]
    C -- はい --> E["Webhookへ通知"]
    E --> F["state.jsonを更新"]
```

1. 検索一覧の最終ページから、現在の最大Robot IDを取得します。
2. `state.json` の `last_seen_id + 1` から最大IDまでを確認します。
3. 実在する新規ページを1件ずつ通知します。
4. 通知成功ごとに `state.json` を更新します。

IDに欠番があっても、その先まで確認します。検索一覧の構造を解析できない場合は、未通知のまま成功扱いにせずエラー終了します。

## GitHub Actionsで運用する

### 1. Discord Webhookを用意する

通知先チャンネルの設定からWebhook URLを作成します。URLをリポジトリ内のファイルへ直接書かないでください。

### 2. GitHub Secretを登録する

リポジトリの次の画面を開きます。

`Settings > Secrets and variables > Actions > New repository secret`

| Name | Value |
| --- | --- |
| `DISCORD_WEBHOOK_URL` | Discordで作成したWebhook URL |

Discord以外へJSONを送る場合は、代わりに `NOTIFY_WEBHOOK_URL` を登録できます。どちらか一方が必要です。

### 3. 初回実行を確認する

1. リポジトリの **Actions** を開きます。
2. **Watch ROBO-ONE garage** を選びます。
3. **Run workflow** を実行します。
4. `Run watcher` が成功することを確認します。

手動実行ではデフォルトブランチ（通常は `main`）を選んでください。待機後や再実行時も、そのブランチの最新の `state.json` から監視を再開します。

GitHub Actionsでは `REQUIRE_NOTIFICATION=true` のため、通知先が未設定ならエラーになります。以降は定期実行され、`state.json` に変更がある場合だけ自動でcommit・pushします。

## ローカルで確認する

推奨環境は、GitHub Actionsと同じPython 3.12です。外部パッケージは使用しません。

```bash
python watch_robo_one.py
```

特定のRobot IDだけを確認する場合:

```bash
python watch_robo_one.py --probe 1966
```

`--probe` はページが存在すれば終了コード `0`、未作成なら `1` を返します。ローカルの通知設定は `.env.example` を `.env.local` にコピーして記入します。

> [!CAUTION]
> `.env.local` とWebhook URLはcommitしないでください。Webhook URLが外部へ漏れた場合は、Discord側で削除して作り直してください。

## 設定

| 環境変数 | 既定値 | 説明 |
| --- | --- | --- |
| `DISCORD_WEBHOOK_URL` | 未設定 | Discordへ通知します。設定時はこちらを優先します。 |
| `NOTIFY_WEBHOOK_URL` | 未設定 | Discord以外のWebhookへJSONを送信します。 |
| `ROBO_ONE_START_ID` | `state.json` の値 | 監視開始位置を一時的に上書きします。 |
| `REQUEST_TIMEOUT` | `20` | HTTPリクエストのタイムアウト秒数です。 |
| `REQUIRE_NOTIFICATION` | `false` | `true` の場合、通知先が未設定ならエラー終了します。 |

Discord以外のWebhookには次のJSONを送信します。

```json
{
  "robot_id": 1930,
  "name": "sample",
  "team_name": "sample team",
  "country": "日本",
  "comment": "sample comment",
  "url": "https://www.robo-one.com/rankings/view/1930",
  "image_url": "https://www.robo-one.com/upload/robots/example.jpg"
}
```

## トラブルシューティング

| 症状 | 確認すること |
| --- | --- |
| Actionsは成功したが通知がない | 新規ロボットがなければ正常です。通知は新規ページ発見時だけ送信します。 |
| `no notification webhook is configured` | `DISCORD_WEBHOOK_URL` または `NOTIFY_WEBHOOK_URL` をGitHub Secretsへ登録します。 |
| 定刻に実行されない | GitHub Actionsの定期実行は遅延・欠落する場合があります。必要なら手動実行します。 |
| `No robot IDs found` | ROBO-ONE検索ページの構造が変わった可能性があります。パーサーの更新が必要です。 |
| 同じ通知が届く | 通知後に状態のcommit・pushが失敗していないか、Actionsログを確認します。 |

## Xへの自動投稿

GitHub ActionsでROBO-ONEの新規ロボットガレージを検出し、ロボット名・チーム名・公式URLを `@roboone_garage` から投稿します。ワークフローの `X_POST_ENABLED` は有効です。認証設定が揃うまでXへの接続はスキップされます。

- X開発者アプリはOAuth 2.0のサーバー向けアプリ（Web App / Automated App / Bot）として設定します。登録済みのコールバックを使用する認可コード＋PKCEフローで `@roboone_garage` を認可し、`tweet.read`、`tweet.write`、`users.read`、`offline.access` を付与します。コードをトークンに交換した際の初回リフレッシュトークンを使います。
- GitHubの `x-posting` Environment Secretsに `X_CLIENT_ID`、`X_CLIENT_SECRET`、`X_REFRESH_TOKEN`、`X_SECRET_STORE_TOKEN` を設定します。最後の項目には、このリポジトリだけを対象に `Environments: Read and write` を付与したfine-grained GitHubトークンが必要です。リポジトリ全体のActions Secretsには同じ名前を登録しないでください。
- 認証設定後の初回実行は、認証先が `@roboone_garage` であることを確認し、その時点の最大Robot IDを `x_state.json` に保存して終了します。次回以降、この開始位置より大きい新規IDを投稿します。
- 初回と投稿候補がある実行では、リフレッシュトークンを1回使用します。新しいリフレッシュトークンを暗号化して同じEnvironment Secretに保存できた時点で、取得したアクセストークンを使用します。更新結果が不明な場合や新しいトークンを失った場合は、元のアカウントで再認可し、初回リフレッシュトークンを入れ直す必要があります。
- 投稿前に対象IDを `pending_id` としてGitHubに保存し、投稿成功後にXの投稿IDと処理済みRobot IDを保存します。通信切断や保存失敗で `pending_id` が残った場合は、別の投稿も含め自動送信を停止します。Xの投稿履歴で対象IDを照合し、投稿済みなら `last_seen_id` と `last_post_id` を更新して `pending_id` を外します。投稿がなかったと確認できた場合だけ、`last_seen_id` を進めずに `pending_id` を外します。

投稿せずに文面を確認するには、プレビューで検出を始めるRobot IDを指定します。プレビューではROBO-ONE公式サイトの読み取りだけを行い、Xへの接続や状態ファイルへの保存は行いません。

```bash
python post_robo_one_to_x.py --since-id 2020
```

## テスト

```bash
python -m unittest -v
```

テストは外部通信を行わず、最新IDの抽出、欠番を含む走査、通知設定、通知後の状態保存を確認します。
OAuth 2.0の模擬テストも実行する場合は、先に `python -m pip install requests==2.32.5 PyNaCl==1.6.2` で依存パッケージを導入します。
