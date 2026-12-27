# 卡牌对战 · Visual Coding 网页游戏 · 困难 —— 炉烬三关

一道「卡牌对战 · 困难」题：原始需求、输入素材、参考成品、验收 rubric 四部分同仓，另附来源与授权说明和数据生成脚本。

题目是一页卡牌对战网页游戏：玩家生命 24、能量 4、每回合补到 4 张手牌，用 12 张牌连过三关。难度落在状态层数与结算顺序的耦合上——灼烧与易伤两种层数、护盾回合末清零、敌方意图预告与蓄力翻倍。

## 目录

```
task/
  01-brief/需求原文.md          牌表、敌方数值、规则 R1–R8、状态快照、日志格式、固定到达路径
  02-inputs/cards.csv           牌表：id,name,cost,kind,value
  02-inputs/foes.csv            三关敌方数值：stage,foe_hp,pattern
  02-inputs/参考图-牌桌.svg      牌桌布局参考图（自绘）
  03-reference/                 参考成品：index.html、src/、assets/、README.md
  04-rubric/rubric.md           验收 rubric：视觉 3 条、功能 5 条、定量 3 条
  04-rubric/check.py            自动判定脚本
  05-licenses/来源与授权.md      逐项来源与授权口径
  tools/build_deck.py           由两份 CSV 生成 src/deck_data.js
```

## 怎么跑

参考成品零构建、零外链，不需要联网或安装依赖：

- 双击 `task/03-reference/index.html`。
- 或起静态站点：`python -m http.server 4173 --directory task/03-reference`，再访问 `http://127.0.0.1:4173/`。

## 怎么判

```
python task/04-rubric/check.py
```

在仓库根目录运行。需要 Python 3 与 Playwright 的 Chromium（`pip install playwright` 后 `playwright install chromium`）。脚本用 file:// 与本地静态服务各打开一次页面，只用真实鼠标点击手牌与「结束回合」，读 `window.__DUEL_STATE__` 与界面读数，逐条输出 pass/fail 与实测值；全部通过时退出码为 0，任一条失败即非零退出。判据与判定办法见 `task/04-rubric/rubric.md`。

## 授权

素材与代码均为本单自造。授权委托方用于 AI 模型训练与评测，允许改写加工；样本仅供委托方评测与训练，不转售、不再分发。详见 `task/05-licenses/来源与授权.md`。
