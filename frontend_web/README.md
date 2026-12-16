# TIPI-J System – フロントエンド (Vue 3 + Vite)

教師向けのWebアプリであり、ホーム (グループ分け)、生徒管理、TIPI-J診断、履歴の各ページからなる。データ (生徒、スコア、
グループ分け履歴) はPythonバックエンドが保持し、フロントエンドは `/api` のJSON APIを呼び出す。開発時は、Viteが
`/api` を `http://127.0.0.1:8000` へ転送する (`vite.config.js`)。

## 実行

先にバックエンドを起動する (リポジトリのルートで実行):

```powershell
uvicorn backend.app.main:app --reload --port 8000
```

次にフロントエンドを起動する:

```powershell
cd frontend_web
npm install
npm run dev      # http://localhost:5173
npm test         # 単体テストとコンポーネントテスト (Vitest)
npm run build    # dist/ への本番ビルド
```

このノートPCでは、Windowsのアプリケーション制御 (Application Control) が `node_modules` 内のRollup/esbuildの
ネイティブバイナリをブロックするため、`package.json` でそれらをWebAssembly版 (`@rollup/wasm-node`、
`esbuild-wasm`) に置き換えている。少し遅くなるが、動作は同じである。

バックエンドが起動していない場合、ページは空の状態で開き、「サーバに接続できません。バックエンドを起動してください」
と表示される。テストはバックエンドを必要としない (`tests/fixtures/fakeApi.js` がAPIをメモリ上で再現し、`fetch` を
置き換える)。

## 構成

| パス | 内容 |
|---|---|
| `src/App.vue` | 外枠: サイドバー + 現在のページ (keep-aliveで保持するため、診断の途中でページを切り替えても内容は失われない) |
| `src/store.js` | 共有のリアクティブな状態と**すべての**アクション (起動時の読み込み、生徒の保存/削除、スコア、グループ分け)。明らかな入力エラーはその場で検出し、それ以外はAPIを呼び出して、その応答で状態を更新する |
| `src/lib/api.js` | `fetch` の薄いラッパー。JSONを返し、エラー時はサーバの `detail` (日本語のメッセージ) を投げる |
| `src/lib/tipi.js` | TIPI-Jの項目、尺度、特性 (ラベル + 色)、採点 |
| `src/lib/grouping.js` | グループサイズの解析とグループごとの特性の平均 (グループ分け自体はサーバで実行する) |
| `src/pages/*.vue` | 1ページにつき1コンポーネント (`AuthPage.vue` はログインと新規登録を `mode` で切り替える。`#login`、`#signup`) |
| `src/components/*.vue` | サイドバー、ロゴ (`BrandLogo.vue`)、パスワード欄 (`PasswordInput.vue`、目のボタンと Caps Lock の表示)、トースト (`showToast(…, { error: true })` は赤で長め)、モーダル (`BaseModal.vue`、`<Teleport to="body">` で表示)、確認ダイアログ、グループのグリッド、レーダーチャート、生徒フォーム |
| `tests/setup.js` | テストでは Teleport をその場に描画する (ダイアログを `wrapper.find()` で探せるように) |
| `src/styles/style.css` | 全体のデザイン (クラス名は最初の版から変更していない) |
| `tests/fixtures/` | テスト用のデモデータ (`sampleData.js`) と、APIのメモリ上の偽物 (`fakeApi.js`) |
| `legacy/` | 元のプレーンなHTML/JS版 (参照用)。この版が承認されれば削除してよい |

特性の色は2か所で定義されており、両者を一致させる必要がある: `src/lib/tipi.js` の `TRAITS[].color` / `.light` と、
`src/styles/style.css` の `.trait-E` … `.trait-O` (`--trait` / `--trait-light`) である。

## 既知の課題

- `src/lib/tipi.js` の項目と尺度の文言は、実際に使用する前に、公式のTIPI-Jの文面 (小塩ほか 2012) と一字一句
  照合する必要がある。
- ログインしないとアプリは使えない。起動時に `GET /api/auth/me` で確認し、未ログインならログイン画面へ移る
  (`ui.user`、`ui.authChecked`、`store.js` の `checkSession` / `login` / `signup` / `logout`)。ログイン状態はサーバの
  HttpOnly Cookie で管理する。使用中にAPIが401を返したら (期限切れ)、画面のデータを消してログイン画面へ戻る。
- 新規登録したアカウントはそのままログインする。誰でも新規登録でき、どのアカウントも同じ生徒データを見る。
