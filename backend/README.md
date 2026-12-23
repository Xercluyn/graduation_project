# TIPI-J System – バックエンド (FastAPI + SQLite)

`frontend_web/` の教師向けWebアプリのためのAPIサーバである。生徒 (学籍番号、名前、TIPI-Jスコア)、グループ人数の
設定、グループ分けの履歴をSQLiteに保存し、グループ分けは既存のライブラリ `attention.classlevel.roster` /
`attention.classlevel.seating` (標準ライブラリのみ) で行う。教室のノートPCへ渡す `groups.json` も出力する。
教員アカウント (新規登録・ログイン) もSQLiteで管理し、`/api/auth/` 以外のAPIはログインしていないと使えない (401)。

## セットアップ

リポジトリのルートで、Python 3.10以上を使う:

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -e ".[dev]" -r backend/requirements.txt
```

`pip install -e .` でグループ分けのライブラリ (`attention`) が入る。カメラ用の `cv` は不要である。

## 実行

リポジトリのルートで実行する:

```powershell
uvicorn backend.app.main:app --reload --port 8000
```

- `http://127.0.0.1:8000/docs` でAPIを手で試せる (FastAPIの自動ドキュメント)。
- 開発中のフロントエンド (`npm run dev`、`http://localhost:5173`) はViteが `/api` をこのサーバへ転送する。CORSも
  `http://localhost:5173` と `http://127.0.0.1:5173` を許可している。
- `frontend_web/dist` があれば (`npm run build` の後)、このサーバが `/` でそれも配信する。

| 環境変数 | 内容 |
|---|---|
| `TIPI_DB_PATH` | データベースのファイル (既定: `backend/data/tipi.db`。`backend/data/` はGitに含めない) |
| `TIPI_SEED` | `0` にすると、空のデータベースにデモデータを入れない (既定では、初回起動時に `sampleData.js` と同じ架空の生徒40名、うち16名がTIPI-J登録済み、を入れる) |

## API

すべてJSONで、パスは `/api` から始まる。エラーは `{"detail": "<日本語のメッセージ>"}` で、ステータスは
400 / 401 / 404 / 409 である。メッセージはフロントエンドの `src/store.js` と同じ文言を使う (形式の誤ったリクエストも
422ではなく400になる)。

| メソッド / パス | 本文 → 応答 |
|---|---|
| `GET /api/state` | → `{groupSize, students: [{id, name, registered, scores\|null}], history: [記録]}` (履歴は新しい順) |
| `POST /api/students` | `{id, name, registered, scores\|null}` → 生徒。学籍番号が使用済みなら409 |
| `PUT /api/students/{id}` | 同じ本文 (学籍番号の変更も可) → 生徒。対象がなければ404 |
| `DELETE /api/students/{id}` | → 204。対象がなければ404 |
| `PUT /api/students/{id}/scores` | `{scores}` → 生徒 (registered = true になる) |
| `GET /api/students/next-id` | → `{id}` (最大の学籍番号 + 1、生徒がいなければ `"251001"`) |
| `PUT /api/settings/group-size` | `{groupSize}` (2〜10) → `{groupSize}` |
| `POST /api/groupings` | `{groupSize}` → 記録。TIPI-J登録済みの生徒が2名未満なら400。本文を省くと保存済みのグループ人数を使う |
| `GET /api/groupings/{id}` | → 記録 |
| `GET /api/groupings/{id}/groups.json` | → `groups-<layoutId>.json` のダウンロード (`seating.validate_groups` で検査済み) |
| `POST /api/auth/signup` | `{name, email, password}` → 201 `{id, name, email}`、そのままログインする (Cookie)。メールアドレスが登録済みなら409 |
| `POST /api/auth/login` | `{email, password}` → `{id, name, email}` とセッションのCookie。違えば401 |
| `GET /api/auth/me` | → ログイン中の `{id, name, email}`。未ログインなら401 |
| `POST /api/auth/logout` | → 204。セッションを消し、Cookieも消す |
| `POST /api/auth/student/signup` | `{id, password}` → 201 `{role: "student", id, name, registered, scores}`、そのままログインする (Cookie)。学籍番号が生徒一覧になければ404、登録済みなら409 |
| `POST /api/auth/student/login` | `{id, password}` → 同じ形の生徒とセッションのCookie。違えば401 |
| `PUT /api/student/scores` | `{scores}` → ログイン中の生徒 (自分の記録だけ。registered = true になる)。生徒のアカウント専用 |

`/api/auth/` 以外はすべてログインが必要で、なければ401 `{"detail": "ログインしてください"}` になる。
生徒のアカウント (学籍番号 + パスワード。先生が生徒一覧に登録した学籍番号だけ作れる) は `/api/student/` だけを使え、
それ以外は403 `{"detail": "先生のアカウントでログインしてください"}`。先生のアカウントで `/api/student/` は403になる。
`GET /api/auth/me` は先生なら `{id, name, email}`、生徒なら `{role: "student", id, name, registered, scores}` を返す。

スコア `scores` は `{E, A, C, N, O}` で、それぞれ1〜7 (2項目の平均) である。

履歴の記録 (教師用):

```json
{
  "id": "hist-1765845015000", "createdAt": "2026/12/16 09:30", "groupSize": 5, "memberCount": 16,
  "layoutId": "layout-20261216-093015",
  "groups": [
    {"name": "グループA", "letter": "A", "tier": 1, "score": 1.0, "expected": 0.83, "risk_tier3": 0.21,
     "members": [{"id": "251001", "name": "佐藤 陽向", "scores": {"E": 2.5, "A": 3.0, "C": 2.5, "N": 2.0, "O": 3.0}}]}
  ]
}
```

`score` / `expected` は0〜1の割合、`tier` は1〜3、`risk_tier3` はtier 3 (規則1〜3のいずれかを満たさない) である
確率である。初期データの履歴 `hist-init-1` は旧JS版のグループ分けで作ったものなので、これらの値と `groups.json`
を持たない。

## 教員アカウントとログイン

`POST /api/auth/signup` は `teachers` テーブル (`id, name, email, password_hash, created_at`) に保存する。

- メールアドレスは前後の空白を除いて小文字にしてから保存する。大文字小文字だけが違うアドレスは重複 (409) になる。
- パスワードは8〜128文字。平文では保存せず、アカウントごとのランダムな salt を使った PBKDF2-HMAC-SHA256
  (60万回、標準ライブラリのみ、`backend/app/auth.py`) のハッシュだけを保存する。応答にもハッシュは含めない。
- エラーの文言はフロントエンドの `src/pages/AuthPage.vue` と同じにする。
- ログインはメールアドレスで探したアカウントのハッシュと `verify_password` で照合する。メールアドレスが無い場合も
  パスワードが違う場合も、同じ401「メールアドレスまたはパスワードが正しくありません」を返す (登録の有無を明かさない)。
- ログインに成功すると、ランダムなトークンを `tipi_session` Cookie (HttpOnly、SameSite=Lax、7日) で渡す。
  データベースの `sessions` テーブルにはトークンのSHA-256だけを保存する。ログアウトでその行を消す。期限切れの行は
  次のログイン時に消す。
- Cookieは `secure=False` (http://localhost で動かすため)。HTTPSで公開するときは `main.py` の `start_session` で
  `secure=True` にすること。
- 制限: 誰でも新規登録でき、どのアカウントも同じ生徒データを見る (アカウントごとのデータの分離はない)。

## グループ分け

1. TIPI-J登録済みの生徒のスコア (1〜7) を2倍してライブラリの尺度 (2〜14) に直し、`roster.class_probs` を
   クラス全体に対して1回だけ呼ぶ (高い/低いはクラスの中央値が基準)。
2. グループ人数 k、生徒 N 名なら、グループ数は ceil(N / k)、各グループの人数の差は1人以内にする
   (16名、k = 5 → 4, 4, 4, 4)。グループ名は A〜Z、その後 AA, AB, … である。
3. `seating.assign(..., "traits", seed)` で根拠に基づく基準を満たすように配置し、`seating.export_groups` で
   グループごとの点数と `groups.json` を作る (すべて `treatment` 区分)。

## groups.json とプライバシー

生徒には登録時に仮名ID (`s001`, `s002`, …) が割り当てられる。仮名IDは再利用されず、学籍番号を変更しても
変わらない。`groups.json` に含まれるのは、座席IDと仮名ID、グループ単位の数値 (score / tier / expected /
risk_tier3) だけであり、学籍番号、名前、特性スコアは含まれない (`seating.validate_groups` が余分なキーを
拒否する)。名前とスコアはこのサーバのデータベース (`backend/data/tipi.db`) にだけ保存されるので、このファイルを
共有したりGitに追加したりしないこと。

## テスト

```powershell
.\.venv\Scripts\python -m pytest backend/tests tests/classlevel -q
```

テストは毎回一時ファイルのデータベースを使う (`backend/tests/conftest.py`)。
