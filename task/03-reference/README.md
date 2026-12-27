# 炉烬三关 · 参考成品

一页卡牌对战：玩家生命 24、能量 4、每回合补到 4 张手牌，连过三关。零构建、零外链、无第三方库，牌面全部用 CSS 绘制。

## 启动

下面的命令都在仓库根目录运行，任选一种，都不需要联网或安装依赖：

- 双击 `task/03-reference/index.html`，用浏览器打开。
- 起一个静态站点再访问 `http://127.0.0.1:4173/`：

  ```
  python -m http.server 4173 --directory task/03-reference
  ```

## 怎么玩

- 点击手牌出牌：能量立即扣该牌费用，效果立即结算。能量不足的牌置灰，点不动。
- 点「结束回合」后依次结算：① 敌方灼烧扣血并减 1 层 → ② 敌方按意图牌行动（攻击、防御，或蓄力使下一回合攻击伤害翻倍）→ ③ 护盾清零、易伤层数减 1 → ④ 能量回到 4，补牌到 4 张。
- 敌方生命归零过关，共三关；玩家生命归零判负。换关后的 300 毫秒是输入锁，这期间点击手牌与「结束回合」都不生效。
- 右侧日志逐条记录出牌与结算。

完整规则见 `task/01-brief/需求原文.md` 的 R1–R8。

## 构建

页面本身没有构建步骤。页面数据 `task/03-reference/src/deck_data.js` 由 `task/tools/build_deck.py` 从 `task/02-inputs/cards.csv` 与 `task/02-inputs/foes.csv` 生成（脚本只用 Python 标准库）。在仓库根目录运行：

```
python task/tools/build_deck.py              # 读两份 CSV，写 src/deck_data.js
python task/tools/build_deck.py --emit-csv   # 由脚本内置牌表写出两份 CSV
python task/tools/build_deck.py --check      # 只校验两份 CSV，不写文件
```

改了 CSV 之后重新运行第一条命令即可。脚本会校验取值范围：类型只能是 attack / shield / burn / vuln，费用 1–4，数值 1–99，蓄力 N 的下一项必须是攻击 N。

## 判定

在仓库根目录运行：

```
python task/04-rubric/check.py
```

需要 Python 3 与 Playwright 的 Chromium。脚本用 file:// 与本地静态服务各打开一次页面，逐条输出判据的 pass/fail 与实测值。

## 窗口尺寸

页面按 1280×720 设计，这个尺寸下没有横向与纵向滚动条。实测（Chromium 147 无头）：

| 视口 | 结果 |
|---|---|
| 1280×720 | 无滚动条 |
| 1024×768 | 出现横向滚动条（页面宽 1180）。牌桌 0–880、手牌 16–660、「结束回合」按钮 674–864 都在视口内，可以正常点击；被裁的是右侧日志面板 880–1180 中 1024 以后的部分，要横向滚动才看全 |
| 1280×600 | 出现纵向滚动条（页面高 640）。手牌区底部 26 像素被裁，牌面与按钮仍可点 |

没有做触屏适配。

## 文件

| 文件 | 内容 |
|---|---|
| `index.html` | 页面骨架 |
| `assets/table.css` | 牌桌、牌面、意图牌与日志的样式 |
| `src/deck_data.js` | 生成物：12 张牌与三关敌方数据 |
| `src/game.js` | 对局逻辑、状态快照 `window.__DUEL_STATE__` 与渲染 |
