# アーキテクチャ: TIPI-J Webシステムと教室側プログラム

2つの独立したシステムであり、両者の間では小さな一方向の受け渡しが1回だけ行われる。

```
友人のWebシステム (Python, サーバ)                   教室のノートPC (本プログラム, オフライン)
- TIPI-Jフォーム (公式文言), 同意/オプトアウト       - カメラ -> キーポイント -> ラベル (フレームは保存しない)
- 実際の学籍番号 -> 仮名ID; 実IDはここに残る         - クラス / グループ / フェーズ別の結果, AI要約
- 1回限りのグループ分け: attention.classlevel        - 前後比較実験の分析
  .roster + .seating をインポート (書き換えなし)     - 授業履歴とレポート, ローカルに保存
        |  groups.json (1回のみ, ファイルで: USB/ダウンロード)
        +--------------------------------------------> ノートPC
```

## 役割

| Webシステム (友人担当、Pythonバックエンド) | 教室のノートPC (本プログラム) |
|---|---|
| TIPI-J質問紙 (小塩研究室の公式文言) と同意 / オプトアウト | RTSPによるカメラ映像の取得、キーポイント、注意ラベル |
| 生徒は実際の学籍番号を入力し、サーバがそれを仮名ID (`s017`) に対応付ける | 仮名IDとグループ記号のみを扱う |
| 特性スコアを保存する。特性スコアがサーバの外に出ることはない | 特性スコアや確率を受け取ることはない |
| 本リポジトリのライブラリ (`roster.py`、`seating.py`) で**1回限りの**グループ分けを実行する | 座席マップ (`seatmap.py`): グループ記号 = 物理的な机 |
| `groups.json` を1回だけエクスポートする | クラス・グループ・フェーズ別の結果、ローカル履歴、AI要約 (ローカルモデル) |
| — | 実験分析: `compare.py`、`validate.py --groups` |

## データの流れ

- **一方向かつ1回のみ:** Web → ノートPCの方向に、ファイルとして渡す (ダウンロードしてからUSBでコピーする)。ノートPCが
  サーバに接続することはなく、サーバからもノートPCには到達できない (ノートPCはスマートフォンのテザリングに接続している)。
- **結果はノートPCに残る。** 授業の結果、要約、映像はいずれもアップロードしない。フレームは一切保存しない。
- 配置は**1回だけ**作成する (処置群セクションはビッグファイブのルールに基づき、対照群セクションはランダム)。性格に基づいて
  生徒を何度も並べ替えることはしない。

## `groups.json` の仕様

```json
{
  "standard": "v1.0",
  "layout_id": "layout-20261215-090000",
  "created": "2026-12-15T09:00:00+00:00",
  "groups": {
    "A": {"section": "treatment", "size": 5, "score": 0.93, "tier": 1, "expected": 0.88, "risk_tier3": 0.12,
          "members": [{"seat": "A1", "student_id": "s017"}, {"seat": "A2", "student_id": "s004"}]},
    "E": {"section": "control", "size": 5, "score": 0.78, "tier": 3, "expected": 0.74, "risk_tier3": 0.41,
          "members": [{"seat": "E1", "student_id": "s022"}]}
  }
}
```

| フィールド | 意味 |
|---|---|
| `standard` | グループ分け基準のバージョン (`seating.STANDARD_VERSION`) |
| `layout_id`、`created` | この配置を識別する。履歴には配置が変わった時点が記録される |
| グループのキー | グループ記号 = その机グループの座席マップ上の記号 (`seatmap.py`、1グループにつき1文字) |
| `section` | `treatment` (ビッグファイブのルール) または `control` (ランダム) |
| `size` | メンバー数 |
| `score` | 基準との一致度、0..1 (成功確率ではない) |
| `tier` | 1 = 全ルールを満たす、2 = ルール1-3を満たす、3 = 避けるべき |
| `expected` | TIPI-Jの測定誤差を考慮した期待スコア 0..1 |
| `risk_tier3` | そのグループが実際にはルール1、2、3のいずれかを満たさない確率 |
| `members` | メンバーごとに厳密に `{seat, student_id}` のみ。`student_id` は仮名ID |

`seating.validate_groups` (`write_groups_json` / `load_groups_json` から使われる) が検査するルール:
各座席の記号がそのグループのキーと一致すること、同じ座席や生徒が2回以上現れないこと、`size` = メンバー数であること、
数値が範囲内であること、そして**それ以外のキーが存在しないこと** (これにより特性データが紛れ込むことを防ぐ)。

**仮名ID:** 生徒はWebフォームに実際の学籍番号を入力する。サーバはエクスポート前にそれを
仮名IDに置き換える。実ID ↔ 仮名IDの対応表は**サーバ上にのみ**保持される。

## Webバックエンドからのライブラリの利用

グループ分けのコードはPython標準ライブラリのみを使うため、バックエンドはCV関連の依存パッケージなしで本リポジトリを
インストールできる (`cv` extraは教室のノートPC用である):

```
pip install "attention @ git+<repo-url>"          # Webバックエンド: 依存関係なし
pip install -e ".[cv,dev]"                         # 教室のノートPC
```

```python
from attention.classlevel.roster import load_roster
from attention.classlevel.seating import assign, export_groups, write_groups_json

students = load_roster("students.csv")          # student_id (仮名ID), consent, tipi1..tipi10
treat = [s for s in students if s.student_id in treatment_ids]
ctrl = [s for s in students if s.student_id in control_ids]
seats_t = ["A1", "A2", "A3", "A4", "A5", "B1", ...]   # グループA-Dの座席ID (座席マップから)
seats_c = ["E1", "E2", ...]                           # グループE-Hの座席ID

assignment = {**assign(treat, seats_t, "traits", seed=0), **assign(ctrl, seats_c, "random", seed=1)}
sections = {**{g: "treatment" for g in "ABCD"}, **{g: "control" for g in "EFGH"}}
write_groups_json(export_groups(assignment, students, sections), "groups.json")
```

クラス全体を1回の `load_roster` 呼び出しで読み込むこと。ある特性が「高い」かどうかは、クラスの中央値を基準に判定される。
同じ処理はコマンドラインからも実行できる (`--groups-out` は既存のファイルに追記するため、セクションごとに1回ずつ
実行する):

```
python -m attention.classlevel.seating --roster students.csv --seats seats.json --section A,B,C,D --mode traits --out t.csv --groups-out groups.json
python -m attention.classlevel.seating --roster students.csv --seats seats.json --section E,F,G,H --mode random --seed 1 --out c.csv --groups-out groups.json
```

## ノートPC側

- `experiment.json` では、机や座席ファイルを列挙する代わりに配置ファイルを指定できる:
  `{"groups": "groups.json", "sessions": [{"seats_csv": "l1.class.seats.csv", "phase": "before"}, ...]}`。
  処置群/対照群は `section` から、座席は `members` から取得する (セッション自身の `seating_csv` があればそちらが優先される。
  例えば、生徒が別の席に座っていた "before" の授業の場合)。
- `python -m attention.classlevel.compare experiment.json`: セクションごとに差の差分析 (difference-in-differences) を行う。
  座席が不明な場合、生徒ごとの表は省略される。
- `python -m attention.classlevel.validate experiment.json --groups groups.json`: 各グループの
  `expected` スコアとカメラで測った注意との相関を求める。名簿や特性データは不要である (`--fit` には `--roster` が必要)。
