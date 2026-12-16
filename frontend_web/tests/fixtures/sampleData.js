// Demo data for the tests (fictional names). The back end seeds the same data on first start.

const SAMPLE_NAMES = [
  "佐藤 陽向", "鈴木 結衣", "高橋 蓮", "田中 芽依", "伊藤 湊",
  "渡辺 葵", "山本 朔", "中村 凛", "小林 悠真", "加藤 陽菜",
  "吉田 颯太", "山田 澪", "佐々木 陸", "山口 心春", "松本 朝陽",
  "井上 莉子", "木村 律", "林 栞", "斎藤 晴", "清水 杏",
  "山崎 瑛太", "森 紬", "池田 碧", "橋本 結菜", "阿部 樹",
  "石川 彩花", "山下 昊", "中島 美咲", "前田 蒼", "藤田 優奈",
  "後藤 暖", "岡田 詩", "長谷川 奏太", "村上 琴音", "近藤 煌",
  "坂本 穂乃香", "遠藤 壮真", "青木 乃愛", "藤井 蒼空", "西村 千尋",
];

const round1 = (x) => Math.round(x * 10) / 10;

export function createSampleState() {
  const students = SAMPLE_NAMES.map((name, i) => {
    const registered = i < 16;
    return {
      id: String(251001 + i),
      name,
      registered,
      scores: registered
        ? {
            E: round1(2.5 + ((i * 1.3) % 4.5)),
            A: round1(3.0 + ((i * 1.7) % 4.0)),
            C: round1(2.5 + ((i * 1.1) % 4.5)),
            N: round1(2.0 + ((i * 1.9) % 4.5)),
            O: round1(3.0 + ((i * 1.5) % 4.0)),
          }
        : null,
    };
  });

  const pick = (from, to) =>
    students.slice(from, to).map(({ id, name, scores }) => ({ id, name, scores: { ...scores } }));

  return {
    groupSize: 5,
    students,
    history: [
      {
        id: "hist-init-1",
        createdAt: "2026/12/01 14:30",
        groupSize: 5,
        memberCount: 15,
        groups: [
          { name: "第1グループ", members: pick(0, 5) },
          { name: "第2グループ", members: pick(5, 10) },
          { name: "第3グループ", members: pick(10, 15) },
        ],
      },
    ],
  };
}
