# TIPI-J System – フロントエンド (Vue 3 + Vite)

教師向けのWebアプリであり、ホーム (グループ分け)、生徒管理、TIPI-J診断、履歴の各ページからなる。これはプロトタイプであり、
Pythonバックエンドができるまでは、データをブラウザ内 (localStorage) に保持する。

## 実行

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

## 構成

| パス | 内容 |
|---|---|
| `src/App.vue` | 外枠: サイドバー + 現在のページ (keep-aliveで保持するため、診断の途中でページを切り替えても内容は失われない) |
| `src/store.js` | 共有のリアクティブな状態と**すべての**アクション (生徒の保存/削除、スコア、グループ分け)。バックエンドの導入時に、これらを1つずつAPI呼び出しに置き換える |
| `src/lib/tipi.js` | TIPI-Jの項目、尺度、特性 (ラベル + 色)、採点 |
| `src/lib/grouping.js` | グループサイズの解析と、ブラウザ内での暫定的なグループ分け |
| `src/lib/storage.js`、`sampleData.js` | 検証付きのlocalStorage、デモデータ |
| `src/pages/*.vue` | 1ページにつき1コンポーネント |
| `src/components/*.vue` | サイドバー、トースト、モーダル、確認ダイアログ、グループのグリッド、レーダーチャート、生徒フォーム |
| `src/styles/style.css` | 全体のデザイン (クラス名は最初の版から変更していない) |
| `legacy/` | 元のプレーンなHTML/JS版 (参照用)。この版が承認されれば削除してよい |

特性の色は2か所で定義されており、両者を一致させる必要がある: `src/lib/tipi.js` の `TRAITS[].color` と、
`src/styles/style.css` の `.trait-E` … `.trait-O` である。

## 既知の課題 (バックエンド段階)

- `src/lib/tipi.js` の項目と尺度の文言は、実際に使用する前に、公式のTIPI-Jの文面 (小塩ほか 2012) と一字一句
  照合する必要がある。
- 実名と特性スコアがブラウザに保存され、教師に表示されている。プロジェクトの計画では、実IDとスコアはサーバに保持し、
  教室のノートPCには仮名IDのみを渡す (`docs/architecture.md`)。
- ここでのグループ分けは特性の平均値を均等にするものである。本来のグループ分けは、サーバ上で
  `attention.classlevel.seating` (エビデンスに基づく基準) を用いて実行すべきである。
- ログアウトはまだ何もしない (ログイン機能がない)。
