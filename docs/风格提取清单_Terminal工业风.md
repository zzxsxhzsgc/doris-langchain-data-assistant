# 风格提取清单 · Terminal Industries（工业技术风）

> 用途：把 Awwwards 获奖站点拆成可复用的 design tokens / 规则，供 `extract-taste` 的 `taste/<slug>/` 画布或任意 AI 编码工具落地。
> 主参考：**Terminal Industries**（<https://terminal-industries.com>，REJOUICE® × PROPAGANDE）
> 本清单里标 `≈` 的数值是整理拟合值，落地前建议用 extract-taste 的 `measure.mjs` 实测校准；未标 `≈` 的颜色、字体、组件尺寸来自公开拆解与 token 文档。

---

## 1. awwwards 灵感候选（3 主选 + 1 备选）

| 站点 | 奖项（核实） | 风格关键词 | 适合提取什么 |
| --- | --- | --- | --- |
| **Terminal Industries**（terminal-industries.com，REJOUICE × PROPAGANDE） | Awwwards **SOTD 2025-09-03**（总评 7.68 / Developer Award 7.89，动效 8.80）+ **SOTM 2025-09** | 工业技术风；白画布 + 墨绿近黑 `#052424` + 单一酸性青柠 `#ABFF02`；SuisseIntl 大标题紧负字距；Geist Mono 11px 大写标注；浮动胶囊导航；缺口卡片；里程表开场 | 配色角色、字体比例、按钮/卡片/导航规则、hover 反色、切角动效 —— **本次采用为主参考** |
| **AVATR VISION XPECTRA**（vision.avatr.com，Mubien） | Awwwards **SOTD + Developer Award 2025-11-12**（7.26） | 克制的双色调编辑感：深灰黑 `#242428` + 冷雾灰白 `#EEEDF8`；单一几何无衬线 300/400；display 40/48；大留白滚动叙事 | 大面积留白、浅色字重、编辑式字号层级（偏汽车 luxury editorial） |
| **Dropbox Brand**（brand.dropbox.com，Dropbox Brand Studio × Daybreak Studio） | Awwwards **SOTD 2025-02-12**（7.67）+ SOTM + FWA | 细线编辑网格（pale blue lines）；DB Sharp Grotesk 可变字体（可拉伸）+ Atlas Grotesk + Noto Sans Mono 标注；Dropbox Blue `#0061FE` / Coconut `#F7F5F2` / Graphite `#1E1919` | 网格系统、可变字体交互、品牌手册式章节节奏 |
| 备选：**Lando Norris**（landonorris.com，OFF+BRAND.） | Awwwards **SOTD 2025-11-17**（8.18）；多个二手来源称 SOTY 2025 | 黑 `#111112` + 霓虹青柠 `#D2FF00`；Brier 细衬线 × Mona Sans；单切角；等高线纹理；速度感动效 | 暗底荧光色、衬线×无衬线混排、切角母题 |

**选 Terminal Industries 作为提取对象的原因**：它是"数据/运营系统"类产品的官网，配色只有「白 / 墨绿 / 青柠」三角色，组件规则全部有具体数字，最容易在中文数据助手落地页里复刻，而不需要搬运它的 3D/摄影素材。

---

## 2. 假设的 extract-taste 产物结构

```
taste/terminal-industries/
├─ index.html    ← :root 值 + <head> 里的规则 + 每件一个 <template>
└─ canvas.js     ← 从 extract-taste 的 canvas/ 原样复制，不手改
```

`index.html` 的 `<head>`：

```css
:root {
  --taste-ground: #ffffff;
  --taste-ink: #052424;
  --taste-ink-soft: rgba(5, 36, 36, 0.72);
  --taste-line: #c2c2c2;
  --taste-accent: #abff02;
  --taste-card: #f0f0f0;
  --taste-sans: "Inter Tight", "Noto Sans SC", sans-serif; /* 源站 SuisseIntl → 免费替换 */
  --taste-mono: "Geist Mono", ui-monospace, monospace;
  --taste-radius: 8px;
  --taste-radii-card: 24px;
  --taste-ease: cubic-bezier(0.19, 1, 0.22, 1);
}
```

**规则头（与 extract-taste 的 "Writing the values and the rules" 格式一致）：**

```text
Feels:  industrial-technical; white canvas with petrol-green ink; one acid lime only where action or highlight; mono labels wear the instruments, sans speaks the statement
Rules:  - Ink #052424 / body #1F1F1F / soft 70% on #fff; outside #fff & #f0f0f0 #7f7f7f is caption-only
        - Lime #ABFF02 ≤ 10% of any viewport: primary CTA fill, one card, one highlighted word — never a page band
        - Display 400–450 at 73/70 with tracking -1.5 to -3.6px; body 18/25 +0.36px; nav 14–16 / 450
        - Labels & buttons: Geist Mono 11/600, +1.5px, uppercase; card index 13/600, +2.34px
        - Controls radius 8; cards 24; no box-shadow anywhere — depth is tonal (white → #f0f0f0 → #052424)
        - Hover is a lime wash rgba(171,255,2,.106) with lime text/border, 180ms; nothing moves > 6px
Swaps:  SuisseIntl (commercial) → Inter Tight (variable, OFL) or Inter; Geist Mono is open-source (OFL), kept as-is; 中文 → 系统 PingFang SC / Microsoft YaHei / Noto Sans SC
Avoid:  pure black text, shadows, lime page backgrounds, rounding controls past 8px, gradients on light ground, mono as body copy
```

**extract-taste 画布应包含的 pieces（6–14 个，供核对）：**

- `Palette · terminal`（每个颜色按占比排宽）
- `Fonts · SuisseIntl / Geist Mono`（含 swap 标注）
- `Type scale · display → body → mono`
- `Signature · split-curtain + odometer`（1→100 计数从灰→青柠→页脚底色）
- `Button · primary / secondary / ghost`（含 hover / active / focus）
- `Card · notched module`（hover 缺口 + 点击展开）
- `Nav · floating capsule`
- `Motion · lime wash / notch / card widen`
- `Application · pricing or settings card`（把同一套 taste 用到源站没有的界面）

---

## 3. 配色规范（主色 / 辅助色 / 文字色）

| 角色（:root 变量） | 色值 | 使用场景 | 占比 / 禁忌 |
| --- | --- | --- | --- |
| 画布 `--taste-ground` | `#FFFFFF` | 页面主背景、深色段上的文字 | 最大面积（源站测得约 8,964 次像素命中）；不用米色替代 |
| 主墨色 `--taste-ink` | `#052424`（深墨绿，不是纯黑） | 亮底主标题/正文强调、按钮文字、深色带与页脚背景、lime 按钮上的字 | 第二大面积；禁止用 `#000` |
| 主强调 `--taste-accent` | `#ABFF02`（酸性青柠） | 唯一的 primary CTA 填充；暗底标题里的高亮词；列表 hover 的青柠描边/文字；单张特色卡片 | **≤ 10% 可见像素**；不做整段背景；不叠在纯白上当正文色（对比不足） |
| 青柠洗色 `--taste-accent-wash` | `rgba(171,255,2,0.106)`（`#ABFF021B`） | primary 按钮 hover 背景（边描边+文字转青柠） | 仅 hover/active 瞬间 |
| 卡片面 `--taste-card` | `#F0F0F0` | 能力卡、评测卡、浅色容器 | 只用于块状面，不做全页底 |
| 分割线 `--taste-line` | `#C2C2C2` | 1px hairline、表格行线、标签描边 | 亮底细分隔；深底改用 `rgba(255,255,255,.16)` |
| 正文灰 `--taste-ink-soft` | 源站 `#052424B3`（≈ 70% 墨色，约 `rgba(5,36,36,.72)`） | 亮底段落正文、次要说明 | 在 `#F0F0F0` 上对比 ≈ 5.9:1，可作正文 |
| 浅灰字 `--taste-muted` | `#7F7F7F` | 源站卡片说明文字 | 在 `#F0F0F0` 上对比 ≈ 3.7:1，**只作大号/辅助标注**；小正文用 ink-soft |
| 深底次文字 `--taste-on-dark-soft` | `rgba(255,255,255,.64)`（源站 `#FFFFFF99` ≈ 60%） | 深色带上的说明文字、页脚文案 | 在 `#052424` 上对比 > 5:1 |
| 深底浅字 | `#FFFFFF`、`#DDDDDD` | 深色带标题、次级按钮填充 `#DDDDDD` | — |
| 深底控件描边/填充 | `rgba(255,255,255,.15)`、`rgba(255,255,255,.23)` | 浮动导航上的幽灵按钮/链接底、hover 填充 | 实测 `#FFFFFF26` = 15% |
| 正文黑 `#1F1F1F` | 源站亮底 body 文字 | 纯白底长文正文 | 与 `#052424` 二选一，本文档落地用 `#052424` 家族统一 |
| 备用信号橙 `#FB6B3C` | 源站 `:root` 中声明但页面未实测使用 | 如确需告警/异常状态才启用 | 默认不用，避免打破双色 + 灰体系 |

**深色带上的配色规则**：背景 `#052424`；标题 `#FFFFFF`；强调词/标签 `#ABFF02`；说明 `rgba(255,255,255,.64)`；细分隔线 `rgba(255,255,255,.16)`；主按钮仍是青柠底墨字。

---

## 4. 字体层级

| 角色 | 字体 | 字号 / 行高 | 字重 | 字距 | 使用位置 |
| --- | --- | --- | --- | --- | --- |
| Hero 声明（display） | SuisseIntl → **Inter Tight**（中文回退 PingFang / YaHei / Noto Sans SC） | 73.33 / 69.66（≈ 0.95–1.0；移动端 58 / 55.1） | 400（中文标题可用 450–500 补偿笔画） | **-1.47px**（约 -0.02em；70px 备选标题达 -3.6px） | 首屏大标题，含青柠高亮词 |
| 章节标题 H2 | 同上 | 46 / ≈1.05（本落地页放大到 clamp(34–60px)） | 400–450 | -0.46px 到 -1.5px 量级（紧负字距） | 各 section 标题 |
| 三级标题 H3 | 同上 | 20.01 / 29.21（卡片 h3 ≈ 20–24） | 400 | -0.4px | 卡片标题 |
| 正文 Body | 同上 | 18 / 25.2（1.4） | 400 | **+0.36px**（微正字距） | 段落；源站亮底长文 |
| 导航 Nav | 同上 | 14 / 24（桌面测得；移动端 16 / 500 / -0.46px） | 450 | +0.42px | 浮动导航链接 |
| 按钮 / 小标签 | **Geist Mono**（开源，直接保留） | 11 / 13.2 | 600 | **+1.5px**，全大写 | 按钮文字、小标签、微型说明 |
| 卡片编号标签 | Geist Mono | 13 | 600 | **+2.34px**，全大写 | 「01」「02」编号 + 英文小标 |

**比例与用法**
- 正文/标题 ≈ 1 : 4（18 → 73）；Mono 是"仪表上的标注"，不是正文：源站测得正文 6,259 字符 vs Mono 296 字符（≈ 4.7%），全程克制使用。
- 大标题全部**紧负字距 + 短行高**；小标注全部**正字距 + 全大写**——一紧一松是这套字体的节奏来源。

### 字体替换（必须授权的字体 → 免费替代）

| 源站字体 | 授权 | 免费替代 | 说明 |
| --- | --- | --- | --- |
| **SuisseIntl**（Swiss Typefaces，400/450/500/600） | 商业授权，不可随项目分发 | **Inter Tight**（Google Fonts / SIL OFL，可变 100–900）或 Inter；Helvetica Neue 仅作系统回退 | 同为瑞士系 grotesk，字宽略窄、大写紧凑；可变字重可覆盖 400–600。本项目已把 woff2 放到 `static/fonts/inter-tight-latin-wght-normal.woff2`（47 KB） |
| **Geist Mono**（Vercel，400/600） | 开源 SIL OFL | 保留原字体；系统回退 `JetBrains Mono` / `ui-monospace` / Consolas | 本项目已放 `static/fonts/geist-mono-latin-wght-normal.woff2`（23 KB） |
| 中文无衬线 | — | `PingFang SC`（macOS/iOS）、`Microsoft YaHei`（Windows）、`Noto Sans SC`（Linux/Android）系统栈 | 中文每字占 1em，显式放大/收紧字距时按汉字数复核换行；要跨端一致可自托管 Noto Sans SC 子集 |

---

## 5. 核心组件样式规则

### 5.1 浮动导航（Floating capsule nav）
- 定位：页面居中浮动，宽 `min(1360px, 100vw - 32px)`，高 64px，圆角胶囊（`border-radius: 100px`），`top: 16px`，固定吸顶。
- 表面：半透明深底 `rgba(5,36,36,.55)` + `backdrop-filter: blur(16px) saturate(1.25)` + 1px `rgba(255,255,255,.16)` 描边——**不用阴影**。
- 左侧：字标 + 9–10px Mono 副标（细分隔线隔开）；中部链接 14/450，不抢字幕；右侧最多 3 个按钮：拟文字链「登录」+ 灰底「注册」`#DDDDDD` + 青柠主按钮「开始提问」。
- 状态切换：滚到浅色区自动切浅底 `rgba(255,255,255,.88)` + 墨色文字；回到深色带切回深底白字（本落地页已实现）。
- 移动端（≤760px）：只留字标 + 主按钮，其余隐藏，导航高度 58px。

### 5.2 按钮（半径 8px，高 42px）
| 变体 | 静止 | hover / focus | 规格 |
| --- | --- | --- | --- |
| Primary | 底 `#ABFF02`，字 `#052424`，`border: 1px solid transparent` | 底 `rgba(171,255,2,.106)`，字 `#ABFF02`，描边 `#ABFF02`（180ms ease-out） | Geist Mono 11 / 600 / +1.5px 大写；padding 8px 18.66px；高 42px；大号 48px |
| Secondary（深底） | 底 `#FFFFFF` 或 `#DDDDDD`，字 `#052424` | 底 `rgba(255,255,255,.23)` / `rgba(221,221,221,.37)`，字转青柠 | 同上尺寸；浅色区 secondary 改为透明底墨色描边 |
| Outline（深底） | 透明底，白字，描边 `rgba(255,255,255,.34)` | 底 `rgba(255,255,255,.1)`，字/描边青柠 | 同尺寸 |
- **无阴影、无圆角 > 8px、无位移动画**；hover 只做颜色 + 描边；箭头图标 `→` 右移 4px（280ms `cubic-bezier(.19,1,.22,1)`）。
- 按钮文案中文时字距收窄到 `.08em` 左右（中文 + 1.5px 正字距会显松散），英文标签保持 `+1.5px`。

### 5.3 卡片（圆角 24px，面 `#F0F0F0`，内边距 40px）
- 规格：`#F0F0F0` 面、**24px 圆角**、内边距 40px（移动 30/26）、无阴影、无描边；实测源站 332 × 569px。
- 结构：顶部 Mono 13/600/+2.34px 编号 + 英文小标（`01 / FIND TABLES`）→ 中部 h3 20–34px + 正文 15.5–18px（`--taste-ink-soft`）→ 底部 Mono 标签胶囊（1px 描边、radius 8）+ 示例标识。
- 变体：普通面 `#F0F0F0`；反色卡 `#052424`（白字 + 青柠标签，顶部编号青柠）；特色卡 `#ABFF02`（墨字，底部一条 1px 分隔 + `现在去问一句 ↗` 链接）。每屏只出现一张青柠卡。
- **切角动效（Notch）**：卡片右上角默认完整；hover / focus-within 时一块白色遮罩以 `width/height 0 → 46px`、`border-bottom-left-radius: 28px` 滑出，形成"缺口卡片"；再叠加 `translateY(-6px)`，时长 0.5s `cubic-bezier(.19,1,.22,1)`。源站用 clipPath 0→20px + 指针高度阻尼（0.5s power2.out），点击展开卡片宽 0.6s `cubic-bezier(.19,1,.22,1)`、内容上浮 30px（expo.out）——落地页保留"缺口 + 抬升"的轻量版。
- 错落节奏：4 张卡在栅格上依次下移 `0 / 46 / 14 / 62px`，打破齐平；≤1080px 改为横向 scroll-snap 轨道。

### 5.4 输入 / 标签 / 其他控件
- 文本输入（源站测得）：高 38px、padding `4px 0 12px`、墨色 70% 文字、下部细线（underline 式输入），导航字阶 14–16px。
- 标签胶囊：1px 描边（亮底 `#C2C2C2` / 深底 `rgba(255,255,255,.24)`）、radius 8px、Mono 9.5–11px/600/+0.1em。
- 圆角刻度：控件 8px（源站 CSS 出现 103 次）、卡片 24px（另有 12 / 14 / 20 偶发、100px 胶囊）；**不要给卡片再加 8px 外的阴影**。
- 深度：全站 0 阴影。层次靠色面（`#FFFFFF` → `#F0F0F0` → `#052424`）与 1px hairline、以及半透明毛玻璃（仅导航与控制台卡片）。

---

## 6. 留白比例与布局特征

- 画布节奏（源站 1280px 实测总高 15,066px）：**白画布 → 摄影深色 hero → 白底大声明/横排卡片 → 深色 band → 页脚** 的明暗交替；亮色面积占主导，深色 band 作为段落重音。
- 横向栅格：12 列、24px gutter；内容最大宽 1360px，左右留白 `clamp(20px, 4.2vw, 64px)`；大标题块约占 7–8/12 列，注释块只占右侧 3–4 列并与标题底部对齐——不对称、不居中。
- 垂直留白：section 上下 `clamp(96px, 10vw, 150px)`；标题区与内容间距 36–56px；卡片行给错落下沉预留 70–80px 底部缓冲；段内行距 1.7–1.8。
- 间距刻度（源站）：4 / 8 / 12 / 14 / 16 / 18 / 32 / 40 / 48 / 70 / 80 / 96；卡片内 40，卡片间 20，卡片行距标题 40–56。
- 响应式断点：1240（隐藏副标）、1080（隐藏导航链接 / 卡片转横滑 / hero 单列）、760（单列、导航收缩、统计单列）。
- 留白比例建议：文字/内容占视口 ≤ 45–55%，大标题四周至少留 1 行行高的空；深色 band 里大数字之间至少 24px + 错落 16–68px。
- 视觉焦点："一大（超大数字/标题）+ 一细（Mono 标注）+ 一点青柠"。任何一屏不要出现两处青柠主角色。

---

## 7. 动效节奏

| 动作 | 时长 | 缓动 | 说明 |
| --- | --- | --- | --- |
| 按钮 hover 变色 | 180ms | ease-out | 仅颜色/描边，无位移 |
| 卡片切角缺口展开 | 0.5s | `cubic-bezier(.19,1,.22,1)` | 0 → 46px（源站 clipPath 0→20px，0.5s power2.out） |
| 卡片 hover 抬升 | 0.5s | `cubic-bezier(.19,1,.22,1)` | translateY(-6px)；源站点击展宽 0.6s、内容上浮 30px expo.out |
| 首屏元素入场 | 0.85s | `cubic-bezier(.19,1,.22,1)` | 各元素依次延迟 90ms，opacity + translateY(18px) |
| 滚动揭示 | 0.85s | `cubic-bezier(.19,1,.22,1)` | 同组元素按 index 错峰 70ms（上限 420ms），translateY(26px) |
| 数字滚动 | 1.3s | easeOutQuart | 青柠柱状图柱高 0.9s（延迟 0.35s）；评测条 scaleX 1s（延迟 0.15s） |
| 流程行 hover | 0.35s | `cubic-bezier(.19,1,.22,1)` | 整行反色为墨绿底 + 左内边距 16 → 28px |
| 导航底色切换 | 0.4s | `cubic-bezier(.19,1,.22,1)` | 深色带 ↔ 浅色区自动切换 |
| 背景环线旋转 | 90s | linear infinite | 极慢；仅装饰，减少动效时静止 |
- 源站开场是「分幕帘 + 1→100 里程表」；落地页把它降级成**首屏合计数字 0→124,360.76 滚动 + 柱状图生长 + 导航状态切换**，每屏最多一个主动效。
- 必须提供 `prefers-reduced-motion: reduce`：全部 animation/transition 归零、揭示元素直接显示、柱高与进度条直接到终态（源站被指出缺少这一处理，本项目已补）。

---

## 8. 应用到「仓语」落地页的具体改编

| 项 | Terminal Industries 原站 | 本项目落地页 |
| --- | --- | --- |
| 首屏 | 黄昏卡车摄影 + 深色 overlay + 白色浮动导航 | 墨绿 `#052424` + 细线仪表栅格 + 自绘同心环 SVG（仓库网络意象）；右侧控制台卡片回放 3 个真实问答 |
| 字体 | SuisseIntl + Geist Mono | Inter Tight（免费替换）+ Geist Mono（开源保留）+ 系统中文无衬线 |
| 色彩角色 | 白 / 墨绿 / 青柠 / `#f0f0f0` / `#c2c2c2` / `#7f7f7f` | 沿用全部角色；`#7f7f7f` 只用于极小号 mono 辅助标注，正文改用 `--taste-ink-soft` 保证 4.5:1 对比 |
| 卡片 | 横排高窄缺口卡（lime / grey / dark-green 轮换） | 4 张能力卡：灰 / 灰 / 墨绿 / 青柠，编号 01–04，右上角切角 + 抬升，错落 0/46/14/62px |
| 深色带 | 摄影/深绿 band | 「数字，不修辞」4 组实测大数字（62 / 627 / 79 / 25⁄25）；CTA 深色带 + 页脚 |
| 文案 | 物流堆场 OS 文案 | 全部原创：围绕生鲜前置仓数仓的真实元数据、真实 SQL 执行与 25 题评测基线；产品名「仓语 CANGYU」为虚构占位 |
| 图片素材 | 摄影、插画 | 零图片文件：全部 CSS / SVG / 文字绘制；柱状图数字为真实 7 日 GMV |
| 无障碍 | 缺 reduced-motion；卡片文字对比偏低 | 补齐 skip-link、`:focus-visible`、aria tablist、对比度、reduced-motion、无 JS 降级（`.js` 前缀隐藏规则） |

**transparent note：** 以上 "源站实测" 数值来自公开 token 拆解资料与二手 teardown，不是本次现场逐像素测量；`≈` 标注的尺寸、延迟、缓动为拟合值。若你本地装好 extract-taste，请以 `measure.mjs site https://terminal-industries.com <tmp>` 生成的 digest 与截图为准修正清单。

---

## 9. 配合 extract-taste 的 `taste/` 文件夹直接落地

1. 安装（Node 18+ 与一个 Chromium）：
   ```powershell
   npx skills add ibelick/skills --skill extract-taste
   ```
2. 拆解源站生成画布：
   ```powershell
   node <extract-taste>/measure.mjs site https://terminal-industries.com <tmp截图目录>
   ```
   按 SKILL.md 在 `taste/terminal-industries/index.html` 写 `:root` 值 + 规则头 + `<template>` pieces，复制 `canvas.js`；完成后运行
   ```powershell
   node <extract-taste>/measure.mjs check taste/terminal-industries/index.html <tmp>
   ```
   并逐件与源站 1:1 截图对照。**不要**把源站 logo、图片、文案、字体文件放进画布以外的地方。
3. 把下面这段 prompt 发给 AI（或者直接在本项目里 @ 那份 `taste/terminal-industries/index.html`）：

```text
项目根目录有 extract-taste 画布：taste/terminal-industries/index.html（+ canvas.js）。
先读它 <head> 里的 :root 值（--taste-ground / --taste-ink / --taste-ink-soft / --taste-line /
--taste-accent / --taste-card / --taste-sans / --taste-mono / --taste-radius / --taste-ease）
和规则头 Feels / Rules / Swaps / Avoid；再看 Palette、Fonts、Type scale、Signature、Button、
Card、Motion、Application 这些 piece。

现在把这套 taste 用在「仓语」——一个生鲜前置仓数仓的对话式数据助手（Flask + Jinja）——的落地页上：
- 严格沿用画布的颜色角色、字体比例、圆角（控件 8px / 卡片 24px）、无阴影、青柠 ≤10% 的规则；
- 复用画布 Button / Card / Motion 的 CSS 与状态，保留不对称栅格、缺口卡片、里程表式数字滚动与 hover 反色；
- 所有文案重新写（中文），不要出现源站的名字、logo、图片、句子；图片一律用 CSS / SVG 画；
- 付费字体按画布 Swaps 换免费字体（SuisseIntl → Inter Tight；中文用系统 Noto Sans SC / PingFang / YaHei 栈）；
- 输出：templates/landing.html、static/css/landing.css、static/js/landing.js，并在 app.py 的 "/" 路由
  对未登录用户渲染落地页，已登录仍跳 /chat；提供 prefers-reduced-motion 与 :focus-visible 降级。
```

4. 如果项目有 `CLAUDE.md` / `AGENTS.md`，可加一行让 AI 每次 UI 工作前先读画布：
   `Before UI work, read the canvas in taste/terminal-industries: its :root values, header rules and the pieces of the kinds the work needs.`

---

## 10. 落地页文件（已放进本项目，不是单独的新页面）

| 文件 | 作用 |
| --- | --- |
| `templates/landing.html` | Jinja 模板；`app.py` 的 `/` 路由在未登录时渲染它（已登录仍跳 `/chat`） |
| `static/css/landing.css` | 全部 tokens、组件、响应式、reduced-motion；字体 `@font-face` 指向 `static/fonts/` |
| `static/js/landing.js` | 导航深浅切换、控制台 3 个标签页（支持方向键）、数字滚动、滚动揭示 |
| `static/fonts/inter-tight-latin-wght-normal.woff2` | Inter Tight 可变字体（SIL OFL，47 KB，拉丁子集） |
| `static/fonts/geist-mono-latin-wght-normal.woff2` | Geist Mono 可变字体（SIL OFL，23 KB，拉丁子集） |

**上线前需要按实际情况改的地方**
1. **产品名与文案**：「仓语 CANGYU」是占位名，换成你真实项目名；首屏 62 张表 / 627 字段 / 79 血缘 / 25 题等数字改数据后要同步（也出现在 hero 控制台、底账、评测三处）。
2. **控制台示例**：SQL、7 日 GMV 数字、表名来自当前评测库 `fresh_ads`；若线上数据有变（例如服务器 `MAX(dt)` 变了），改成真实结果或把面板改成实时接口渲染。
3. **链接**：导航/CTA 用 `url_for('login')`、`url_for('register')`；「开源项目」如需外链自行替换页脚；登录成功后 `/` 会跳 `/chat`，如需「返回首页」按钮可在 `chat.html` 加链接。
4. **部署**：改的是 `app.py` + 新模板/静态文件，线上服务器 `/opt/data-assistant` 需要重新上传这几个文件并 `systemctl restart data-assistant.service`；本次只在本地验证，没有发布到服务器。
5. **测试**：`scripts/test_web_flow.py` 第一项已从「`/` 302 → /login」改为「`/` 200 落地页且含登录入口」；跑测试前先启动 `python app.py`。
6. **字体与品牌**：Inter Tight / Geist Mono 均为 SIL OFL 可商用分发（保留 OFL 声明文件更规范）；中文若要跨端统一建议自托管 Noto Sans SC 子集；字体子集不含中文，中文由系统字体渲染。
7. **可选增强**：源站的 Signature「分幕帘 + 1→100 里程表」这里只做了简化版数字滚动；如想更接近，可在页面加载时加一次 0.8s 的控制台"通电"过渡（注意首屏可访问性与 reduced-motion）。
8. **A11y 复核**：上线前用 axe/Lighthouse 过一遍；`#7F7F7F` 仅用于极小号辅助标注，不要再拿它写长段正文。

---

## 来源

- [Awwwards – Terminal Industries](https://www.awwwards.com/sites/terminal-industries)（SOTD 2025-09-03 / SOTM 2025-09）
- [Terminal Industries design tokens（plugin87/ux-ui-agent-skills）](https://github.com/plugin87/ux-ui-agent-skills/blob/615d3196cb8d69641df11424bf77111712619dfb/design-systems/library/terminal-industries/DESIGN.md)
- [Animorio – Terminal Industries, how it's made](https://animorio.com/en/journal/terminal-industries-how-its-made/)
- [Awwwards – AVATR VISION XPECTRA](https://www.awwwards.com/sites/avatr-vision-xpectra)（SOTD 2025-11-12）
- [AVATR VISION XPECTRA design tokens（plugin87/ux-ui-agent-skills）](https://github.com/plugin87/ux-ui-agent-skills/blob/615d3196cb8d69641df11424bf77111712619dfb/design-systems/library/avatr-vision-xpectra/DESIGN.md)
- [Rick Creates – Dropbox Brand 拆解](https://rickcreates.com/zh/design/r/2025-02-12-dropbox-brand)
- [Award-Winning Websites 2025–2026 – Agent Study Reference](https://cdn.jsdelivr.net/npm/designgate@1.2.5/docs/award-winners-2025-2026.md)
- [extract-taste（ibelick/skills）](https://github.com/ibelick/skills/blob/62ac2c76e189f040b8088e45be3ff4508b04f1b1/skills/extract-taste/SKILL.md)
- [Rick Creates – Lando Norris 拆解](https://rickcreates.com/design/r/2025-11-20-lando-norris)
