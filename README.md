# 教室における注意・雰囲気分析

卒業研究：カメラから学生の注意を推定してクラスの雰囲気を要約し、授業改善に役立てる。
メインの手法は **クラス単位** である（カメラ1台、集計値のみ。後述）。
**Stage 1** の1人用Webカメラツールは、1人とノートPCのWebカメラ（または録画済み動画）で動作し、
CPU のみで動くため、授業がなくてもテストできる。

「注意している（attentive）」とは、**スクリーンまたは教員**（キャリブレーションした教室前方の領域）を見ていることを指す。
その他の状態：`distracted`、`head_down`（筆記または睡眠。Stage 2 で区別する）、
`eyes_closed`、`absent`。

## セットアップ（Windows、PowerShell）

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
mkdir models
curl.exe -L -o models/face_landmarker.task https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task
```

## クラス単位の雰囲気（メインの手法）

主な出力は **クラス単位** である。時間ウィンドウごとに、検出された学生のうち、前方を向いている（`attentive`）、
頭を下げている（`head_down`）、判定できない（`unknown`。例：自分のノートPCやスマートフォンを見ている。
スマートフォンは学習にも使われるため、注意散漫としては数えない）学生の割合を出す。
`distracted` 列は CSV に残しているが、現時点では常に 0 である。個人の識別も学生ごとのキャリブレーションも行わない。

**カメラ：** TP-Link **Tapo C220**（2560×1440、水平画角 約75°、パン／チルト、RTSP）1台を**教室後方**に置く。
後方キャビネットの上（約1.8 m）に本体の台座で直接置き、前方に向ける。教員机は物が多すぎたためである。
カメラは見える場所にあり、学生には告知している。Tapo C220 の代替として、Tapo C210（3MP、より広い画角）も同じように使える。

> **プロトタイプの範囲（2026-12-16 決定）：** カメラ1台では教室全体は写らず、写るのは**長机1列**のみである。
> プロトタイプなのでこれで良しとする。本書の「クラス単位」の数値は、実際には**その1列**（4〜10人）の値であり、
> 座席マップもその列の座席だけを含む（例：10人の長机 = 2グループ、A1〜A5、B1〜B5）。パン／チルトで
> 列の手前から奥までが収まるように向ける。奥の席がほとんど見えない場合は、プロトタイプでは除外する。
> 卒業論文では、少人数であることをプロトタイプの制約として記述する。座席配置実験では、処置群と対照群の
> グループを同じ列に置く（列に2グループ入る場合）か、授業ごとに交互に入れ替える。

- **設置：** 三脚やマグネットは不要である。台座の下に滑り止めシートまたは剥がせる両面テープを敷き、
  キャビネットが視界を遮らないよう天板の前端近くに置く。必要に応じて小さく頑丈な台で高さを上げる。
  向きは Tapo アプリのパン／チルトで合わせる。
- **電源：** カメラにはバッテリーがない。**9 V / 0.6 A の DC アダプター**（5.5×2.1 mm プラグ、3 m
  ケーブル）で壁のコンセントか延長コードにつなぐか、USB-PD モバイルバッテリーと **PD → 9 V DC トリガーケーブル**
  を使う（通常の 5 V USB モバイルバッテリーでは動かない）。消費電力は約 1.8 W なので、10,000 mAh のバッテリーで授業1日分もつ。
- **後方からの見え方：** 学生は前後方向に伸びる長机に横向きに座るため、横顔で写る。
  前方を見ると**後頭部**がカメラ側を向き、ノートPCを見ると横顔のまま頭が下に傾く。近い列はカメラに近く、
  狭い画角の端では一部が画面外に出る。前方の列は約 10 m 先にある（幅 2560 px で頭1つあたり約 33 px）。
- **プライバシー：** ノートPCの画面は後方から見える。保存するのはキーポイントとウィンドウごとの割合のみで、
  フレームは保存しない（自分自身のテスト録画で `--debug-video` を使う場合を除く）。

> **現状：** このカメラでは実行スクリプトに **`--view back`** を指定する。後方視点では、「後頭部がカメラを
> 向いている」（鼻と目が隠れ、耳と肩が見える）= attentive であり、カメラ側に顔が見える場合は学生が
> 振り返ったことを意味する。**頭が下がっている**のは、鼻が見えていて下向きの角度が `head_down_pitch` 以上の場合
> （耳が見えていても同じ）、または耳の高さ（両肩間の距離で割った値）が `back_head_down_ear` 以下の場合である。
> デフォルトは `--view front`（カメラが教員側にある場合）である。後方視点の
> 閾値は、後方キャビネットからのセルフテストを録画するまで**未調整のデフォルト値**である（後述の
> 「教室での側面視点サンプルの録画」を参照）。調整し、`--thresholds` で保存すること。

**斜め上からの後方視点（2026-12-24 追加、デフォルトは無効）：** 高い位置から斜めに写す場合は、閾値ファイルで次の
ルールを有効にする。`front_dir`（黒板／TV が画像の左なら -1、右なら 1）：その方向を向いた横顔で、奥側の目が隠れ、
頭が下がっていなければ `attentive`。黒板と TV のどちらを見ていても同じ扱いである。`box_head_down`=0.12、
`box_sleep`=0.09：肩からの頭の高さを人物の枠の幅で割った値で、頭の下がりと睡眠姿勢を判定する（肩がカメラに対して
真横になると、従来の `ear_rise` は使えない）。あわせて `front_far_eye`=0.5、`front_max_pitch`=35、
`sleep_max_activity`=0.2 を使う。睡眠姿勢の保持は `sleep_break_seconds`=5 秒までの中断では途切れない。
ノートPCが近くにある場合、後ろにもたれていても `attentive` にはせず `unknown` のままとする。

1. Tapo アプリでカメラを **2.4 GHz** のネットワークに接続する。方法は2つある：
   - **教室の Wi-Fi**（2026-12-14 から使用中）：C220 を接続でき（パスワードのみのネットワーク、2.4 GHz）、
     ノートPCからもカメラに到達できる。ただし同じネットワーク上の他の人もカメラを見つけられ、
     カメラはこの部屋の他の利用者とも共有しているので、これに頼る前に学校に確認すること。
   - **スマートフォンのテザリング（ホットスポット）** を 2.4 GHz モードで使う（iPhone：「互換性を優先」、Android：
     バンド 2.4 GHz）。学校のネットワークが使えない場合や、機器間の通信がブロックされる場合に使う。ホットスポットの名前とパスワードは固定しておく。
2. Tapo アプリで「カメラ設定 → 詳細設定 → **カメラアカウント**」を開き、ユーザー名とパスワードを設定する（RTSP 用）。
   英字と数字のみを使うこと：パスワードに `@` や `:` が入ると `rtsp://` URL が壊れる。これらは決してコミットしない。
3. ノートPCを**同じ**ネットワークに接続し、アプリ（デバイス情報）でカメラの IP を確認する。学校のネットワークでは
   再起動後に IP が変わることがあるので、毎回の授業前に確認する。続いて PowerShell で：
   ```powershell
   Test-NetConnection <camera-ip> -Port 554     # TcpTestSucceeded : True ならノートPCからストリームに到達できる
   ```
   を実行し、VLC でストリームを確認する：`rtsp://user:pass@<camera-ip>:554/stream1`（フル解像度。`stream2` は
   低解像度）。2026-12-14 に確認済み：`stream1` は OpenCV 経由で **2560×1440、15 fps** となる。
4. 毎回の授業前に、Tapo アプリでカメラの向きと IP を確認する（同じカメラを他の人も使っている）。
   同意していない学生が教室にいる間は、カメラを別の方向に向け、何も実行しない。
   カメラのログイン情報を持つ他の人はライブ映像を見られるので、同意書にもその旨を書く必要がある。

以下のコマンドは **PowerShell ウィンドウ**で実行する。Claude Code の `!` 行は Bash で実行されるため、
`.\.venv\Scripts\python` のバックスラッシュが消えてしまう。その場合は `./.venv/Scripts/python` と書く。

```powershell
# カメラからライブ解析（90分経過または Ctrl+C で停止。それでも結果は書き出される）
.\.venv\Scripts\python -m attention.classlevel.run --source rtsp://user:pass@192.168.x.x:554/stream1 --max-seconds 5400
# 録画済み動画、30 秒ウィンドウ、授業イベントのマーカー付き
.\.venv\Scripts\python -m attention.classlevel.run --source lesson.mp4 --window 30 --events events.csv
# グラフ：割合の時系列の積み上げ＋前方を向いている割合の線＋イベントマーカー
.\.venv\Scripts\python -m attention.classlevel.report lesson.class.csv --events lesson.class.events.csv
```

オプション：`--fps 2`（1秒あたりに解析するフレーム数。CPU のみ）、`--window 10`（1行あたりの秒数）、
`--thresholds file.json`（調整済みの `ClassThresholds`）、`--imgsz 1280`。出力 CSV はウィンドウごとに1行で、
`start,end,frames,mean_persons`、4つの割合、および4つの**サブラベル**の割合（後述）を含む。イベントファイルは
自分で入力する単純な `t_seconds,label` 形式の行である（例：`600,exercise start`）。

**サブラベル**（`writing`、`resting` 列は `head_down` の内訳、`laptop_active`、`laptop_passive` 列は
`unknown` の内訳である。読書は現時点では区別しない）：

| サブラベル | ルール（閾値はすべて `ClassThresholds` にあり、未調整のデフォルト値） |
|---|---|
| `writing` | 頭が下がっていて、かつ学生のところで**本／ノート**が検出されている（ノートPC／スマートフォンより本が優先される）。または、使用中の機器がない場合は**手による代理指標**：手首が肩のラインより下にあり、頭から `writing_wrist_dx`=1.0 ボディスケール以内にある。学生を時間方向に追跡している場合、手による代理指標には手首の安定した動き（サンプルフレームあたり `writing_motion_min`=0.12 〜 `writing_motion_max`=0.3 ボディスケール）も必要である。睡眠姿勢のフレームは、手による代理指標では筆記とみなさない。検出器にはペン／鉛筆のクラスがなく、5〜10 m 先ではペンの幅は数ピクセルしかない。 |
| `resting` | 頭が下がっていて筆記しておらず、**睡眠姿勢**（後方視点：耳が肩のライン上またはそれより下（`sleep_ear_rise`=0.0）、または鼻が急な角度で下を向いている（`sleep_pitch`=65°）。前方視点：`sleep_head_height`=0.3 頭サイズ。体の活動量 ≤ `sleep_max_activity`=0.1）が `sleep_pose_seconds`=30 続くエピソード、または合計で `rest_minutes`=7 続くエピソード。`rest_gap_seconds`=20 までの途切れはエピソードを分断せず、**エピソード全体**のラベルを付け直す。 |
| `laptop_active` | ノートPCの時間（ノートPCありの UNKNOWN）：手首がノートPCのキーボード領域内にあり（`keyboard_margin`=0.5）、直近 `active_window_seconds`=10 以内にそこで手の動きが `laptop_hand_motion_min`=0.05 以上あり、かつ後ろにもたれていない。 |
| `laptop_passive` | ノートPCの時間で、アクティブではなく、手がキーボードから離れているか静止しており、前かがみでない（頭の高さ ≥ `lean_back_head_height`=0.6 ボディスケール、または不明）状態が `passive_minutes`=2 続く。 |

**頭が下がっているときの機器の扱い（後方視点）：** 机の上には閉じたノートPCも置かれているため、ノートPCは**手首が
そのキーボード領域内に見えるとき**（`keyboard_margin`）だけ使用中とみなし、`unknown` にする。手が離れていれば
`head_down` のままで、筆記にもなり得る。睡眠姿勢は近くの機器に関係なく常に `head_down`（`resting` には静止と継続時間も
必要）。スマートフォンが検出された場合は、睡眠姿勢を除き `unknown`。スマートフォンが検出されないと、その使用が
`writing` と数えられることがある。前方視点と、頭が上がっているときの扱いは変わらない。

時間に基づくルールでは、`--seats` を指定すると各人を**座席ごと**に追跡し、指定しない場合はメモリ上のトラッカー
（前フレームで最も近い頭）で追跡する。トラッカーの ID は書き出さない。**画面の内容は一切解析しない：**
`laptop_active` / `laptop_passive` は手を動かしているか否かを意味し、課題に取り組んでいるか否かを意味しない。
キーボード／マウスで遊ぶゲームはアクティブに見え、前かがみで見ている動画もアクティブに見える。

**プライバシーのルール**

- 保存するのはウィンドウごとの集計値のみであり、フレーム、キーポイント、個人の識別情報、トラッキング ID は保存しない。
  このツールは生の映像を録画しない。`--debug-video` は注釈付きの動画を書き出すもので、**自分自身の**録画での
  調整専用であり、授業の映像には決して使わない。
- 学生ごとの結果（後述）は同意した学生のみを対象とする。それ以外の学生は匿名の座席 ID のままで、
  クラス単位の数値にのみ含まれる。
- 学生には事前に告知し（カメラは隠さず見える場所にある）、参加を拒否できるようにする。教員と学校の承認なしに
  カメラは使わない。

## 学生ごとの注意（座席単位）

クラスの雰囲気と並行して、注意を**座席ごと**に追跡する。長机の座席は固定なので、検出された各頭を最も近い
座席に対応づける（顔認識は使わない）。教員は学生ごとのヒートマップと表を得られるが、**同意した学生のみ**が対象である。
名前は別の CSV から取得してレポート作成時に結合し、座席ごとの結果 CSV には匿名の座席 ID のみを保持する。

1. **座席マップ（カメラ位置ごとに1回）：** 固定したカメラからフレームを1枚取得し（できれば学生が着席した状態、
   または空の教室）、着席した各頭が写る位置をクリックする。`--auto` を付けると検出された頭から事前入力する。

   ```powershell
   .\.venv\Scripts\python -m attention.classlevel.seatmap runs/reference.jpg --out runs/seats.json --auto
   ```

   左クリックで座席を追加し（A1、A2、…。`n` で次の机 B1、… を開始）、右クリックで最も近い座席を削除する。
   `+`/`-` で対応づけの半径を変更し、`s` で保存、`q` で終了する。カメラを動かしたら座席マップを作り直す。
2. **名前（同意した学生のみ）：** `runs/names.csv` に `seat_id,name` 形式の行を書く（例：`A3,Taro Yamada`）。
   記載のない座席は匿名のままである。学生が席を替える場合は、授業ごとにこのファイルを編集する。
3. **実行とレポート：**

   ```powershell
   .\.venv\Scripts\python -m attention.classlevel.run --source lesson.mp4 --seats runs/seats.json
   .\.venv\Scripts\python -m attention.classlevel.report lesson.class.csv --seats-csv lesson.class.seats.csv --names runs/names.csv
   ```

   レポートは `lesson.class.seats.png`（座席 × 時間の attentive 割合のヒートマップ。灰色 = 不在）を追加し、
   学生ごとに次を表示する：attentive %、`attentive_of_judged`（自分のノートPCなどの UNKNOWN を分母から除いたもの）、
   head down %、distracted %、unknown %、present %。

学生ごとの結果は、1台のカメラから見えた行動を単純なルールで記述したものである。教員にとっての対話のきっかけであり、
成績評価ではない。

## 行動・参加（座席単位）

`--seats` を指定すると、実行スクリプトは `<out>.behaviour.csv` も書き出す。これは座席とウィンドウごとの、
同じキーポイントから得たボディランゲージの信号である（追加のモデルは使わない）。そのセクションでどの座席にも
対応づけられなかった人は、学生ごとの出力すべてから除外される（クラス単位の割合には引き続き含まれる）。

**参加**（挙手は使わない。このクラスではほとんど見られないためである）：処理したフレームにおいて、学生が
**あまり動いておらず**（体の活動量 ≤ `--max-activity`、デフォルト 0.3）、**かつ**頭が**自分のノートPCまたは
前方／教員**のどちらかを向いているか、**または筆記している**場合に参加しているとみなす。resting と
`laptop_passive` は決して参加に数えない。ウィンドウごとの `participation` は、*判定できた*フレーム
（向きと活動量の両方が分かるもの）のうち、これを満たすものの割合である。何も判定できなかった場合は空になる。

| 信号 | 定義（処理したフレームごと） |
|---|---|
| **向き** | `front` = 注意ラベルが attentive（教員／黒板の方を向いている）。`laptop` = 頭が横向きまたは下向きで、**学生の近くでノートPCが検出されている**。`other` = 振り返っている、ノートPCなしで横向き、または使用中の機器なしで頭が下向き（紙への筆記、睡眠）。`unknown` = 頭のキーポイントが使えない。`facing_front_share` / `facing_laptop_share` として出力する。 |
| **起立** | 座席マップにある、その座席の基準となる頭の位置より頭が十分に高い（基準がない場合は不明）。 |
| **振り返り** | 後方視点のみ：後方のカメラ側に顔が見えている（後ろの人の方を向いている、または前方から顔をそらしている）。 |
| **姿勢** | `mean_head_height`：肩のラインからの頭の高さ（ボディスケール単位。低い = 猫背／前かがみ）。 |
| **活動量** | 同じ座席の連続する処理フレーム間での**頭＋肩**の平均移動量（ボディスケール単位。そわそわ／動いている）。座席が空いた後はリセットされる。タイピングや筆記がそわそわとして数えられないよう、手首は除外する（`body_activity`。`hand_activity` = 手首の移動量。どちらも行動 CSV に含まれる）。静止画像では検出器のジッターだけで約 0.02〜0.12 となったため、デフォルトの 0.3 はこのノイズの下限より上にある。 |

```powershell
.\.venv\Scripts\python -m attention.classlevel.run --source lesson.mp4 --seats runs/seats.json --view back
.\.venv\Scripts\python -m attention.classlevel.report lesson.class.csv --seats-csv lesson.class.seats.csv `
    --behaviour-csv lesson.class.behaviour.csv --names runs/names.csv
```

レポートは学生ごとの表に参加 %、前方を向いている %、ノートPCを向いている %、起立 %、振り返り %、平均活動量を追加し、
`lesson.class.behaviour.png`（ウィンドウごとのクラスの参加 %。第2軸に平均活動量と `--max-activity` の閾値線）
を書き出す。`--debug-video`（自分自身の録画のみ）では、各ラベルの横に `F`（前方）/ `L`（ノートPC）/
`S`（起立）/ `T`（振り返り）を表示する。

**制約：** すべての閾値は、セルフテストで確認するまで未調整のデフォルト値である。学生は机を挟んで向かい合って
座るため、**向かいの人と話していることと、横向きで自分のノートPCの画面を見ていることは確実には区別できない**。
ノートPCが検出されていれば、どちらも `laptop` と数える。ノートPCが**学生の近くで検出されて**いなければ、
それを見ていても `other` と数える。使用中の機器なしで頭が下がっている場合は、**筆記**（本／ノート、または頭の下の
机上にある手）と認識されたときのみ参加として数える。

**グループごと：** `--seats` を指定すると、実行スクリプトは `<out>.groups.csv` も書き出す。グループ（座席の
アルファベット：A1、A2 → A）とウィンドウごとに1行で、列は `start,end,group,frames,present,attentive,head_down,writing,resting,unknown,
laptop_active,laptop_passive,attentive_of_judged,participation` である（`present` = 在席したメンバーのフレーム数で、
割合はその中での値）。

## 授業フェーズ、履歴、日次サマリー

ここで説明する処理はすべて、上記の CSV からノートPC上で実行する。何もアップロードしない。

**フェーズごとのレポート。** イベントファイルがあると、レポートは授業をフェーズにも分割する。各イベントが
次のイベントまで続くフェーズを開始し、最初のイベントより前の時間はフェーズ `start` となる。表を表示し、
`<lesson>.class.phases.csv`（継続時間で重み付けした割合、サブラベル、および `--behaviour-csv` を指定した場合は
フェーズごとの参加）を書き出す。

```powershell
.\.venv\Scripts\python -m attention.classlevel.report lesson.class.csv --events lesson.class.events.csv
```

**ローカル履歴。** `run` はすべての授業を `runs/history/history.csv` に追加する（授業ごとに1行：日付、ISO 週、
カバー率、全体の割合、参加、フェーズごとの attentive 割合、`--groups` から得た座席配置の `layout_id`、
`--thresholds` ファイルのハッシュ）。同じ授業を再実行すると、その行が置き換えられる。追加しない場合は
`--no-history` を指定する。授業を手動で追加またはやり直す場合は `history add` を使う。`history trend` は
授業ごと・週ごとの割合をグラフにし、座席配置や閾値が変わった箇所にマーカーを付ける（閾値を調整し直すと
数値がずれるため、そのマーカーでの急な変化はクラスの変化ではない）。

```powershell
.\.venv\Scripts\python -m attention.classlevel.history add lesson.class.csv --date 2026-12-14 --groups groups.json
.\.venv\Scripts\python -m attention.classlevel.history trend
```

**日次サマリー（日本語）。** `summary` は授業の CSV からファクトシートを作成し（同じ場所にある `.groups.csv`、
`.behaviour.csv`、`.events.csv` と履歴は自動で読み込まれる）、それを1文の見出しと、短い段落に分けた固定の
日本語の文に変換する（テンプレート。常に事実に忠実）。さらに任意で、**ローカル**モデルに再構成させることもできる：
モデル自身の見出しと、文を統合・並べ替えた 2〜4 個の短い段落である。書き換えが採用されるのは、すべての数値と
グループのアルファベットがテンプレート由来であり、増減を表す語が各変化と一致し、因果を表す表現（ので、ため、原因、影響、…）
も評価的な語（良好、悪い、問題、…）も含まず、すべてのフェーズラベルと注意書きが残っており、欠けている所見がなく、
1行目が1文の見出しである場合に限る。そうでなければ、理由を伝えてモデルに1回だけ再試行させ、それでも駄目なら
テンプレートを使う。授業イベントがある場合、「最大の低下」はフェーズ内でのみ測る（時間区間は各フェーズの開始で
リセットされる）ため、例えばグループワークの開始時に予想される変化は低下として報告されない。出力：
`<lesson>.class.summary.md`（「AI 作成、数値検証済み」または「テンプレート」と表示し、太字の見出し、段落、
数値の表を続ける）と `<lesson>.class.summary.json`（事実、チェック結果、モデル）。日本語は Git Bash と
PowerShell で正しく表示される（ツールがコンソールを UTF-8 に切り替える）。モデルに渡るのは数値、自分で付けたイベントラベル、グループのアルファベットのみであり、名前や ID は渡らない。
閾値を調整したら `--tuned` を指定する（指定しない場合、サマリーには閾値が未調整のデフォルト値である旨が書かれる）。

```powershell
.\.venv\Scripts\python -m attention.classlevel.summary lesson.class.csv                       # テンプレートのみ
.\.venv\Scripts\python -m attention.classlevel.summary lesson.class.csv --backend local --model qwen3:8b
```

テンプレートがデフォルトであり、推奨する出力である。合成した90分の授業での最初のテストでは、Qwen3 8B は
1回の再試行の後にようやくチェックに合格し（最初の試行では数値が1つ抜けていた）、CPU で 122 s かかり、
情報量の少ない見出しを書き、フェーズの数値を1つ繰り返した。チェックは誤った事実は検出するが、ぎこちない
言い回しは検出しない。`--backend local` は日常のサマリー用ではなく、モデルの比較（例：後で 14B モデルを試す）に使う。

**Ollama のセットアップ（無料。ダウンロード後はオフラインで動作）：**

```powershell
winget install Ollama.Ollama
ollama pull qwen3:8b
ollama run qwen3:8b "こんにちは"   # 簡易テスト。続いて実行場所を確認する：
ollama ps                          # PROCESSOR 列：GPU（Vulkan 経由の Intel Arc）または CPU
```

ローカルのモデルタグのみを使うこと：`-cloud` で終わるタグは Ollama のサーバー上で実行される。サーバーは
`127.0.0.1:11434` でのみ待ち受ける。設計と評価計画：[docs/ai-daily-summary.md](docs/ai-daily-summary.md)。

## 発表用 GUI（ローカル）

保存済みの授業の再生とライブ表示を行うページ。このノートPC（`127.0.0.1`）でのみ動作し、映像の保存やアップロードは
行わない。

```powershell
.\.venv\Scripts\python -m attention.gui                    # 保存済みの授業の再生のみ
$env:ATTENTION_SOURCE = "rtsp://user:pass@192.168.x.x:554/stream1"
.\.venv\Scripts\python -m attention.gui --seats runs/seats.json --thresholds runs/thresholds_back.json --view back
```

カメラは `--source`（Webカメラ番号、動画ファイル、RTSP）または環境変数 `ATTENTION_SOURCE` でのみ指定でき、
アドレスやパスワードはページに表示されない。ライブ中の数値は暫定値で、停止すると後処理を行い、
`runs/class_<日時>.csv` に保存する（履歴には追加しない）。

「AI summary」ボタンは、クラス全体の数値だけをこのノートPC上の Ollama（`qwen3:8b`）に渡し、2〜3文の要約を作る。
数値・向き・因果表現などのチェックに2回続けて落ちた場合は固定文を表示する。判定できなかった割合は必ず含める。
結果は `runs/<授業>.ai_summary.json` に保存し、授業データが変わると無効になる。ライブ実行中は使えない。

## 座席配置実験（Big Five / TIPI-J）

目的：このシステムを測定ツールとして用い、性格に基づく席替えがクラスの雰囲気を改善するかを検証する。
性格は無料の Big Five 質問紙 **TIPI-J**（日本語版 Ten Item Personality Inventory、小塩・阿部・カトローニ 2012。
10 項目、1〜7）による**自己報告**であり、**映像から推定することは決してない**。
参加するのは同意した学生のみで、分析ファイルでは仮名の `student_id` を使う（実名は使わない）。
TIPI-J は研究目的なら無料で使用できる（小塩ほか 2012 を引用すること。利用条件は [docs/grouping-evidence.md](docs/grouping-evidence.md)）。
学生が互いの得点を見ることはなく、タイプ名やラベルも一切表示しない。

名簿 `students.csv`：`student_id,consent` に加え、5つの特性得点
`extraversion,agreeableness,conscientiousness,neuroticism,openness`（各 2〜14）**または** 10 個の回答そのもの
`tipi1..tipi10`（各 1〜7）の**いずれか**を含める。後者の場合はツールが自動で得点化する（各特性 = 正方向項目 + (8 − 逆転項目)：
E = 1 + (8−6)、A = 7 + (8−2)、C = 3 + (8−8)、N = 4 + (8−9)、O = 5 + (8−10)）。TIPI-J の項目文と回答選択肢は、
公式の質問紙にある公式の文言をそのまま使うこと
(https://oshio.w.waseda.jp/wp-content/uploads/2024/04/TIPI-J.pdf)。同意のある行のみを残す。ある特性が「高い」とは、
同意した学生の中央値より上であることを意味する（クラス内での相対値）。神経症傾向は保存するが使用しない。

手順：

1. **ベースライン（2〜3 回の授業）：** 現在の座席配置のまま `--seats` を付けて記録する。授業ごとに座席ファイル
   `seat_id,student_id`（例：`A3,s017`）を書く。
   **グループ：** 分析における「机（table）」とは、一緒に座る **4〜6 人**の1グループである（`seatmap.py` における
   座席 ID の1つのアルファベット。`n` で次のグループを開始し、ctrl+クリックで座席を現在のグループに移す）。
   10 人掛けの長机は2グループになり、約 40 人なら約 8 グループ（A〜H）となる。座席配置ツールは 4〜6 人の範囲外の
   グループについて警告を出す。
2. **席替え：** グループを処置群セクション（特性に基づく座席配置）と対照群セクション（ランダムな座席配置）に分ける。
   `--mode traits` は、エビデンスの強さで等級付けしたグループ編成基準を机ごとに適用する（出典とエビデンスの等級：
   [docs/grouping-evidence.md](docs/grouping-evidence.md)）：
   1. `e_mix`：外向性が高いメンバーが机の 1/3〜2/3 を占める（外向的な人が多すぎると課題への集中が損なわれる。
      Barry & Stewart 1997）
   2. `has_high_A`：協調性が高いメンバーが少なくとも1人いる（チーム内の協調性の最小値。Bell 2007）
   3. `has_high_C`：勤勉性が高いメンバーが少なくとも1人いる（チームの勤勉性。Bell 2007）
   4. `o_mix`：開放性が混在している（ソフトな項目。エビデンスは弱い）

   これらは元の研究が測定した特性である。「相性の良いペア」の表はない：それを支持するエビデンスがないためである。ツールはルールごとに `ok`/`FAIL` を表示し、
   すべての机について区分（tier）を表示する（基準 v1.0：**1** すべてのルールに合格、**2** ルール 1〜3 に合格、**3** ルール 1、2、3 の
   いずれかが不合格 = 避ける）。すべての机が tier 1 または 2 であれば、その配置は基準を満たす。さらに、机ごとと配置全体について
   **基準スコア（%）** を、ランダムな座席配置での平均と並べて表示する（tier 1 > 88.9%、tier 2 = 88.9%、tier 3 ≤ 77.8%）。
   この % は基準との一致度であり、予測される成功率ではない。席替えの後は、グループに**構造化された協同学習課題**（共通の目標、
   個人の役割）を与える：協同的な構造には、どのような性格の組み合わせよりもはるかに強いエビデンスがある。次の座席配置を
   生成する：

   ```powershell
   .\.venv\Scripts\python -m attention.classlevel.seating --roster students.csv --seats runs/seats.json --section A,B,C,D --mode traits --seed 0 --out runs/seating_next.csv
   .\.venv\Scripts\python -m attention.classlevel.seating --roster students.csv --seats runs/seats.json --section E,F,G,H --mode random --seed 1
   ```

3. **事後（2〜3 回の授業）：** 同じ方法で再び記録する。
4. **比較：** `experiment.json` に授業を列挙する（パスはこのファイルからの相対パス）：

   ```json
   {"treatment": ["A", "B", "C", "D"], "control": ["E", "F", "G", "H"],
    "sessions": [
      {"seats_csv": "l1.class.seats.csv", "seating_csv": "l1.seating.csv", "phase": "before"},
      {"seats_csv": "l2.class.seats.csv", "seating_csv": "l2.seating.csv", "phase": "before"},
      {"seats_csv": "l3.class.seats.csv", "seating_csv": "l3.seating.csv", "phase": "after"},
      {"seats_csv": "l4.class.seats.csv", "seating_csv": "l4.seating.csv", "phase": "after"}]}
   ```

   ```powershell
   .\.venv\Scripts\python -m attention.classlevel.compare runs/experiment/experiment.json
   ```

   出力：`compare_groups.csv`（グループとフェーズごと）、`compare_students.csv`（学生ごとの事前／事後と
   対応のある差）、`compare.png`、および `attentive_of_judged` に対する差の差（difference-in-differences）
   （(処置群の事後 - 事前) - (対照群の事後 - 事前)）と、授業単位のブートストラップによる 95% CI の表示。
5. **このクラスで基準を検証する：** 基準スコアが高いほど注意も高いか？

   ```powershell
   .\.venv\Scripts\python -m attention.classlevel.validate runs/experiment/experiment.json --roster students.csv
   .\.venv\Scripts\python -m attention.classlevel.validate runs/experiment/experiment.json --roster students.csv --fit
   ```

   机のスコアと `attentive_of_judged` の Spearman 相関、並べ替え検定の p 値（机は同じ授業内で比較する）を表示し、
   `validate.csv` を出力する。机×授業が 15 件未満の場合は、基準を支持も棄却もできない旨の警告を出す。`--fit`
   （重みの調整。提案のみ）には少なくとも 30 件が必要である。教員が許可すれば、授業ごとに小さな作業グループ（4〜6 人）を
   入れ替えることで、はるかに多くのデータが得られる。

**測定の不確かさ：** 2 項目の尺度はノイズが大きいため、各学生について各特性が高い確率を求める。
P(high) = Φ((score − class median) / SEM_trait) であり、SEM_trait = SD × √(1 − test-retest r) は
TIPI-J の公式論文の値から求める（0.99〜1.45 点。`roster.py` の `NORMS` / `SEM`）。ちょうど中央値にいる学生は
0.5 となる。各机には `expected~xx%`（基準スコアの期待値）と `risk(tier3)=yy%`（その机が実際に主要なルールに
不合格となる確率）も表示する。これらは独立性を仮定したポアソン二項モデルで計算し、座席の探索はこのリスクを最小化する。

卒業論文で述べるべき制約：席替えには**教員の了承**が必要である。TIPI-J は特性ごとに2項目しかないため
信頼性が低く、クラスの中央値に近い学生はその特性について実質的に不明である。
「高い」はクラスの中央値に対する相対値なので、クラスの構成員に依存する。確率は独立性を仮定している。
**性格のペアの相性を支持するエビデンスはなく**、メタ分析ではチームの成果に対する性格構成の効果は**小さい**。フェーズあたりの授業数が少ないと CI は広くなる（フェーズあたりの授業が 2 回未満の場合、ツールは注意を表示する）。
また授業内容は授業ごとに異なる（対照群セクションはそれを吸収するためにある）。

## 使い方（Stage 1：1人・Webカメラでのセルフテスト）

**キャリブレーションとライブ追跡**（Webカメラ 0）：

```powershell
.\.venv\Scripts\python -m attention.live
```

キャリブレーションは2段階である：スクリーンを見て SPACE を押し（3 s）、次に机の上を見下ろして SPACE を押す
（3 s）。キャリブレーションは `runs/calibration.json` に保存される。`q` で停止する。各フレームは
`runs/session_<time>.csv`（`t,state,expected,yaw,pitch,roll,ear`）に記録される。

**スクリプト化されたセルフテスト**（他の人なしで正解データを得る）：画面上の指示
（スクリーンを見る、スクリーンのすぐ横（約20〜30°）の教員の位置を見る、横を見る、下を見る、目を閉じる、席を離れる）に従い、
ステップが変わるたびにビープ音を鳴らし、最後に正解率と混同行列を表示する：

```powershell
.\.venv\Scripts\python -m attention.live --protocol
.\.venv\Scripts\python -m attention.live --protocol --calibration runs/calibration.json   # キャリブレーションを再利用
```

**追跡しながら録画**：`--record` を付けると、生の映像（オーバーレイなし）を CSV の隣に `runs/session_<time>.mp4`
として保存し、さらに `runs/session_<time>.protocol.json`（フレーム時刻、キャリブレーションの時間帯、プロトコルの
ステップ、開始時刻）も保存する。`--resolution 1920x1080` はカメラにそのサイズを要求し、実際に得られたサイズを表示する。

**録画のオフライン再生**：対応する `.protocol.json` は自動で読み込まれる。プロトコルのタイミングから
`expected` 列を埋め、`--calibration` が指定されていなければ、録画されたスクリーン／机を見る姿勢から
キャリブレーションをやり直す。出力は `<video>.replay.csv` である。

```powershell
.\.venv\Scripts\python -m attention.live --source runs/session_xxx.mp4 --no-display
.\.venv\Scripts\python -m attention.live --source runs/session_xxx.mp4 --no-display --thresholds runs/thresholds.json
```

**その他の動画**（タイミング JSON なし）：Webカメラで作成したキャリブレーションを渡す：

```powershell
.\.venv\Scripts\python -m attention.live --source recording.mp4 --calibration runs/calibration.json --no-display
```

## 教室での側面視点サンプルの録画

教室のカメラは教室**後方**の後方キャビネットの上にあるため、学生は横と後ろから写る。至近距離の Webカメラでの
結果はこの視点には当てはまらないので、まず自分自身を写した現実的な映像を録画する。空いている教室で、1人で行うこと：

1. 本番のカメラを置く場所、つまり後方キャビネットの上（約1.8 m）にカメラを置き、前方に向ける。
   C220 の `stream1`（2560×1440）から録画する。代替として、同じ場所からスマートフォンで 1x（1080p 以上）で録画してもよい。
   このセッションの映像は**保存される**ので、写ってよいのは自分だけである。同じ列に他の人がいる場合は
   カメラを別の方向に向け、何も録画しない。
   **後方視点のプロトコル（`--protocol back`）：** 動作の順番はメモしておく必要はなく、`--protocol back` が
   ビープ音と画面の指示で次のステップを順に案内する（`attention/evaluation.py` の `BACK_VIEW_PROTOCOL`、
   合計 455 s、キャリブレーションを含めて1席あたり約 8 分）。各ステップの `tag` は `.protocol.json` に保存される：

   | # | 指示 | 期待ラベル | tag | 秒 |
   |---|---|---|---|---|
   | 1 | 黒板／教員を見る | attentive | `attentive` | 20 |
   | 2 | ノートPCの画面を見る | unknown | `laptop` | 20 |
   | 3 | ノートPCでタイピングする | unknown | `laptop_active` | 20 |
   | 4 | 紙に筆記する（机の上にノート） | head_down | `writing` | 20 |
   | 5 | スマートフォンを使う | unknown | `phone` | 15 |
   | 6 | 教室の後方へ振り返る | unknown | `turned` | 15 |
   | 7 | 立ち上がり、前方を向く | attentive | `standing` | 10 |
   | 8 | じっと座り、黒板を見る | attentive | `still` | 20 |
   | 9 | そわそわする（姿勢を変える、動く）が、黒板は見続ける | attentive | `fidget` | 20 |
   | 10 | 机の上で腕に頭を乗せる（睡眠姿勢） | head_down | `resting` | 90 |
   | 11 | キーボードから手を離し、後ろにもたれて画面を見る | unknown | `laptop_passive` | 180 |
   | 12 | カメラの視野から出る | absent | `absent` | 10 |
   | 13 | もう一度黒板を見る | attentive | `attentive` | 15 |

   `still` と `fidget` は活動量の閾値用、`writing`／`resting`／`laptop_active`／`laptop_passive` はサブラベル用である。
   録画後、`.\.venv\Scripts\python -m attention.sideview.demo <video>` を実行してキーポイントを確認する。
2. 席に座り、席ごとに1セッションを行う（2〜3 席：近い、中央、遠い／後方）：

   ```powershell
   # C220（カメラのログイン情報と IP は Tapo アプリで確認）
   .\.venv\Scripts\python -m attention.live --record-only --protocol back --source rtsp://user:pass@<camera-ip>:554/stream1 --start-delay 15
   # 代替：USB カメラ／スマートフォンのカメラをデバイス 1 として使う
   .\.venv\Scripts\python -m attention.live --record-only --protocol back --source 1 --resolution 1920x1080 --start-delay 15
   ```

   `--protocol` だけを付けた場合は、従来どおり Stage 1 の Webカメラ用プロトコルになる。

   `--record-only` は顔モデルを使わない（横からだと失敗することが多い）。キャリブレーションとプロトコルの指示を
   表示して録画するだけである。ノートPCのところで SPACE を **1回**押すと、15 s（`--start-delay`）の間に
   席に着ける。その後はすべて自動で進む：ビープ音で「スクリーンを見る」保持（3 s）が始まり、ビープ音で
   「机の上を見下ろす」に切り替わり（3 s の休止の後に 3 s）、続いてプロトコルが始まり、ステップごとにビープ音が鳴る。
   指示を読めるよう席からノートPCの画面が見えるようにしておくか、ステップの順番（上の表）を
   覚えてビープ音に従う。
3. 席ごとに `runs/session_<time>.mp4` + `.protocol.json` が得られる。それぞれがどの席だったかを書き留めておく。
   これらのファイルは後で、正解データ付きで任意のモデル（顔モデル、身体の骨格推定、頭部姿勢）に通して再生できる。
4. **録画後の解析（Stage 2）：** 席ごとの録画に対して次を実行する：

   ```powershell
   .\.venv\Scripts\python -m attention.sideview.demo runs/session_x.mp4
   .\.venv\Scripts\python -m attention.classlevel.seatmap runs/session_x.mp4 --frame-at 20 --auto --out runs/seats.json
   .\.venv\Scripts\python -m attention.classlevel.protocol_events runs/session_x.protocol.json
   .\.venv\Scripts\python -m attention.classlevel.run --source runs/session_x.mp4 --view back --seats runs/seats.json --events runs/session_x.events.csv --window 5 --no-history --debug-video runs/session_x.debug.mp4
   .\.venv\Scripts\python -m attention.classlevel.report runs/session_x.class.csv --events runs/session_x.events.csv --seats-csv runs/session_x.class.seats.csv --behaviour-csv runs/session_x.class.behaviour.csv
   ```

   `protocol_events` は `.protocol.json` から `runs/session_x.events.csv` を書き出す（各ステップの開始時刻と
   その `tag` を `t_seconds,label` で1行ずつ、最後に `protocol end`）。これを `run`／`report` の `--events` に渡すと、
   グラフとフェーズごとの表にどの動作をしていたかが示される。`--debug-video` と `--no-history` は自分自身の録画専用である：
   `--debug-video` はキーポイントを描いた映像を保存し、`--no-history` はセルフテストを授業履歴に入れないためのものである。

**レポートのグラフ**（状態のタイムライン＋注意 % の移動平均）：

```powershell
.\.venv\Scripts\python -m attention.report runs/session_xxx.csv --window 10
```

**テスト：** `.\.venv\Scripts\python -m pytest`

## ファイル構成

- `attention/features.py`：頭部姿勢（MediaPipe の変換行列から）と目のアスペクト比
- `attention/classifier.py`：2姿勢によるキャリブレーションとルールベースの状態分類器
- `attention/evaluation.py`：スクリプト化されたプロトコル、時間で重み付けした状態の割合、正解率と混同行列
- `attention/live.py`：オーバーレイ、CSV 記録、録画、再生を備えた Webカメラ／動画の実行スクリプト
- `attention/recording.py`：録画のメタデータ（フレーム時刻、キャリブレーションの時間帯、プロトコルのタイミング）
- `attention/report.py`：matplotlib によるレポート
- `attention/sideview/`：YOLO11 の骨格推定キーポイント＋机上の物体（`detect.py`）、横顔でも使える頭部特徴量
  （`features.py`）、座席ごとにキャリブレーションする分類器（`classify.py`）、目視確認（`demo.py`）
- `attention/classlevel/label.py`：キャリブレーション不要の個人ごとのラベル（`ClassThresholds`、`label_person`）、
  前方または後方のカメラ視点に対応
- `attention/classlevel/behaviour.py`：キーポイントから得る個人ごとの行動フラグ（起立、振り返り、頭の
  高さ）、向きの対象（前方／ノートPC／その他）、活動量
- `attention/classlevel/episodes.py`：個人ごとの時間に基づくサブラベル（筆記の動きのチェック、resting、
  ノートPCの active/passive）
- `attention/classlevel/aggregate.py`：フレームごとのカウントとウィンドウごとの割合（クラス、座席ごと、グループごと、
  座席ごとの行動）、CSV の読み書き
- `attention/classlevel/run.py`：クラス単位の実行スクリプト（動画ファイル、Webカメラ、または `rtsp://` ストリーム）
- `attention/classlevel/report.py`：授業イベント付きのクラス単位のグラフ、フェーズごとの表、学生ごとのヒートマップと表
- `attention/classlevel/history.py`：ローカルの授業履歴（授業ごとに1行）と推移グラフ
- `attention/classlevel/summary.py`：ファクトシート、日本語テンプレート、チェックとフォールバック付きのローカル Ollama による書き換え
- `attention/gui/`：発表用のローカル GUI（標準ライブラリの HTTP サーバー、ライブ実行、ページ）
- `attention/classlevel/seats.py`：座席マップ（JSON）、頭→座席の1対1の対応づけ、同意した学生の名前 CSV
- `attention/classlevel/seatmap.py`：座席マップを作成するクリックツール（`--auto` で事前入力）
- `attention/classlevel/protocol_events.py`：録画の `.protocol.json` から授業イベント CSV（ステップごとの `tag`）を作る
- `attention/classlevel/roster.py`、`seating.py`：同意した学生の TIPI-J（Big Five）名簿と、特性のバランスを取った座席配置／ランダムな座席配置
- `attention/classlevel/compare.py`：座席配置実験、グループごと・学生ごとの事前／事後比較、DiD + ブートストラップ CI

## ロードマップ

1. **Stage 1**（完了、2026-12-16 にやり直し）：1人、Webカメラ、頭部姿勢＋目、スクリプト化されたセルフテスト。
   3回の試行で、調整後の閾値の正解率は 80.7%（1回ずつ除外した検証では 76.1%）。顔を約 60° 以上横に向けると
   顔モデルが顔を見失う（「不在」と判定される）。
2. **Stage 2**（現在。コードは実装済みだが、まだ実際に動かしていない）：カメラ1台（後方キャビネット上の Tapo C220、`--view back`、写すのは長机1列のみ）による、クラス単位の雰囲気と
   学生ごとの注意（座席単位、同意した学生のみ）：身体のキーポイントからのキャリブレーション不要のラベル、
   ウィンドウごとの割合、座席ごとのヒートマップ、座席ごとの参加（動きが少ない＋ノートPCまたは前方を
   向いている）、起立、振り返り、姿勢、活動量、授業イベント付きレポート。自分を写したセルフテストの録画は
   `--protocol back`（後方視点用のガイド付きプロトコル）で行う。
3. **Stage 3**（C220 は教室の Wi-Fi で接続済み、ストリームも確認済み、2026-12-14）：後方キャビネットの視点から自分で録画したセッション
   （近い席と遠い席に座り、決まったスケジュールに従う）でクラス単位の閾値を調整し、公開データセット（SCB-Dataset）で評価する。
4. **Stage 4**：教室での試行（教員と学校の承認、および学生の同意を得た上で、参加拒否も可能とする）。
   授業イベントとの対応づけ、授業後のレポート、小テストや自己報告との照合による妥当性検証。
5. **Stage 5**：承認されれば、希望者を対象に学生ごとの精度を改善する（`attention/sideview/classify.py` による
   座席ごとのキャリブレーション、後方の席が小さすぎる場合はカメラを追加）。
6. **座席配置実験**：処置群の机では Big Five（TIPI-J、自己報告）に基づく席替え、対照群の机では
   ランダムな席替えを行い、`attention.classlevel.compare` で事前／事後を測定する（教員の了承が必要）。
7. **AI 日次サマリー**（実装済み、ローカルのみ）：計算した数値（映像は決して使わない）から、各授業の信頼できる
   日本語サマリーを作成し、自動でチェックし、テンプレートによるフォールバックを備える。
   `docs/ai-daily-summary.md` を参照。卒業論文用のモデル比較はまだ行っていない。
