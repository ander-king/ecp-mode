# ECP 按需插拔模块（A 前沿检索 / B 跨域迁移 / C 复用现成成图 Skill）

> **使用原则：按需拼接，不要默认全部塞进主提示词。** 需要查最新论文时把模块 A 附在主提示词后；需要开拓跨域思路时附模块 B；需要出图时附模块 C。不相关的模块不加载，避免占用上下文与注意力稀释。

---

## 模块 A：前沿研究检索与方法核验协议（按需附入主提示词）

当问题可能需要训练截止之后的新方法、跨领域工具或开源实现时，按以下原则检索（工具不可用时如实说明并基于已知知识给候选，标注“待检索核验”）：

1. **检索主通道（已在本机网络环境实测）**：
   - 优先用 **OpenAlex API**（免费、无需 API key，已索引期刊论文与大量 arXiv 预印本）与 **Crossref API**（核验 DOI、标题、年份、期刊）：
     - OpenAlex 查询模板（Python 标准库即可运行）：
       ```python
       import json, urllib.parse, urllib.request
       def search_works(query, date_from="2024-01-01", per_page=8):
           q = urllib.parse.urlencode({
               "search": query,
               "filter": f"from_publication_date:{date_from}",
               "per-page": str(per_page),
               "sort": "relevance_score:desc",
           })
           url = f"https://api.openalex.org/works?{q}"
           req = urllib.request.Request(url, headers={"User-Agent": "ModelingResearch/1.0"})
           with urllib.request.urlopen(req, timeout=15) as r:
               data = json.loads(r.read().decode("utf-8"))
           out = []
           for w in data.get("results", []):
               out.append({
                   "title": w.get("title"), "year": w.get("publication_year"),
                   "date": w.get("publication_date"), "doi": w.get("doi"),
                   "type": w.get("type"), "cited_by": w.get("cited_by_count"),
                   "landing_url": (w.get("primary_location") or {}).get("landing_page_url"),
                   "pdf_url": (w.get("best_oa_location") or {}).get("pdf_url"),
               })
           return out
       ```
     - Crossref DOI 核验：`https://api.crossref.org/works/<DOI>`，返回标题与发表年份必须与拟引用文献一致；核验不了 DOI 的文献只能标为“线索”。
   - 辅助通道：内置 `WebSearch`（适合找新名词、近期综述与 GitHub 实现）。注意：本机直连 `export.arxiv.org` API 实测会超时，**不要把 arXiv 直连作为必经阻塞依赖**——要查 arXiv 最新预印本，用 OpenAlex 按关键词过滤（OpenAlex 已收录 arXiv）或 `WebSearch` 限定 `arxiv.org`。
   - 本地已有的嵌套 Skill 说明文件（可直接读取参考其用法，未自动挂载顶层目录）：`D:\WorkBuddyHome\skills\auto-empirical-research-skills\skills\` 下的 `openalex` 与 `arxiv` 子目录。
2. **检索策略（防漏检与防窄化）**：
   - 不要只拿题目表面名词搜（如只搜某题特定物件），把问题**抽象成机制关键词**搜（如把“某容器散热”抽象为 `thermal runaway propagation phase change material optimal control` 或 `radiative cooling porous structure`），中英文/拉丁缩写交叉检索。
   - 时间窗口：优先近 3 年（当前往前推 36 个月）+ 经典奠基文献；明确区分**同行评审正式论文**、**未经同行评审的预印本（标注“预印本，未经同行评审”）**、**官方文档**与**GitHub 开源仓库**。
3. **反幻觉纪律**：
   - 凡写进最终成果的文献引用，必须提供能在 OpenAlex/Crossref 查到的 DOI 或可访问 URL；标题、作者、年份、发表处不得凭模型记忆补齐。
   - 论文里声称的性能提升（如“提升 23%”）只能在**完全相同的任务与数据集条件下**引用，不得外推成“用在本题必然提升 23%”。
4. **输出形态：方法机制卡（不要贴大段论文原文或论文代码）**
   每张卡 ≤ 150 字，包含：真实出处（作者年份 + DOI/URL + 是否同行评审）→ 核心机制一句话 → 解决什么痛点 → 关键假设 → 在本题数据与机器上可落地路径（所需 Python 库/是否纯手写可复现/预计耗时）→ 主要风险与最小验证办法。

---

## 模块 B：跨领域类比与方法迁移协议（按需附入主提示词）

借鉴结构映射理论（Structure-Mapping）与 SciAgents（跨域知识图谱概念路径桥接）的机制，但**不依赖重型知识图谱软件**，直接在推理与代码小实验中完成：

1. **抽象瓶颈机制（去掉领域名词）**：
   把本题的核心困难改写成一句纯机制语言。例如把“某材料孔道容易被颗粒堵塞”改写为“运动载体在狭窄通道中发生聚集堵塞导致有效通行率非线性骤降”（这样才有机会联想到生物血流/白细胞堵塞微血管、交通流相变或颗粒流堵塞）。注意：**真正跨域的相似来自数学结构与因果机制，而不是表面名词像不像**。
2. **远域候选搜寻（至少跨 2 个不同学科）**：
   从不同领域（生物：菌群趋化、免疫克隆选择、黏菌管网优化、酶促反馈；化学/化工：非平衡相变、催化选择性吸附、膜分离竞争；物理：渗流、退火、自组织临界、耗散结构；信息/经济：分布式共识、博弈均衡等）挑出 2–3 个处理同一机制的成熟模型或算法。
3. **三层结构映射（禁止只做名词替换）**：
   对每个候选，写一张小映射表：
   - **实体映射**：源领域的主体/介质/能量 → 本题对应的变量或算子；
   - **动力学/规律映射**：源领域的变化规则（更新方程、适应度函数、反馈回路） → 本题对应的状态转移、目标泛函或损失函数；
   - **约束与边界映射**：源领域的守恒律与环境约束 → 本题必须满足的硬约束与边界条件。
4. **类比破裂点审查（最关键一步）**：
   明确指出：“这个类比在哪一点会失效？” 例如把生物繁殖/变异机制用于化学配比优化时，生物个体数量可以指数增长而化学物料**严格受质量守恒约束**，必须加入物料守恒投影；把物理退火用于社会经济均衡时，温度在物理中均一而社会主体信息异质。写不出破裂点的类比，往往说明你还没真正理解两个领域。
5. **最小可证伪实验（先证有效，再上全量）**：
   设计一个计算预算小于全量 5% 的小实验，把“跨域迁移方法”与“经典基线方法”放在同一测试数据/合成基准上对比。**有效则进入主线候选并报告实测增益与代价；无效则果断放弃类比**，并在输出中用一句话如实记录“测试过 X 域方法，因 Y 原因不及基线，已弃用”——这同样是高质量科研结论，不丢人也不扣分。

---

## 模块 C：可靠成图协议（完全复用现成成图 Skill，不从零造轮子）

> 原则：**成图优先调用本机已安装、已验证的成熟 Skill**，不重写绘图引擎；提示词只负责路由选择、参数避坑与目视兜底。本机所有推荐路径均已实测可用。

### 1. 按图的目的选择现成工具（模型自主选，不设死板顺序）

- **A 类：标准统计/数据图（48 种内置图型）——主力调用 `academic-figures` Skill**
  - 定位方式：若当前环境已安装 `academic-figures` Skill，使用其目录下的 `scripts/gen_figure.py`（Skill 目录名可能带 `__skillhub` 后缀，以实际安装位置为准）；若未安装，则直接用 matplotlib 编写脚本，不因缺 Skill 卡住任务。
  - 能力范围：折线、散点、柱状/分组柱、箱线/小提琴、热图、森林图、KM 生存曲线（自动风险表）、ROC、校准曲线、DCA、列线图、RCS、亚组森林图、火山图、PCA、UpSet、韦恩图等 48 种；支持 `--from-mermaid` 与 `diagram` 块图。
  - 参考调用命令（把 `<PYTHON>` 换成装有科学计算包的解释器完整路径，把 `<SKILL_DIR>` 换成实际 Skill 目录，避免依赖裸 `python`）：
    ```bash
    "<PYTHON>" -X utf8 -B "<SKILL_DIR>/scripts/gen_figure.py" \
      -t line -d data.json -o fig1 --pub-ready --theme okabe-ito --cjk \
      --title "图题" --xlabel "横轴(含单位)" --ylabel "纵轴(含单位)"
    ```
  - 关键参数与纪律：
    - 投稿/正式报告用 `--pub-ready`（自动含 `--verify` PDF 文字重叠门禁 + `okabe-ito` 色盲安全色板 + PDF/600DPI PNG 双格式 + `.repro` 复跑包）。只想出其中一种格式时也建议加 `--verify --theme okabe-ito --cjk --format pdf`。
    - `--verify` 仅对 **PDF** 生效；退出码含义：`0` 成功且无重叠；`2` 文字重叠（**不要交付，改标签位置/精简图例/放大尺寸后重跑**）；`3` 数据格式错；`4` 环境依赖错；`5` 超时（可 `--timeout 600`）。
    - 不熟悉数据 JSON 格式或选型时，先运行 `gen_figure.py --explain <图型>` 或加 `--quick -d 数据文件` 自动选型；拿不准图型设计时用本地 `figure-designer` Skill 做选图与布局建议。
    - 注意边界：`--journal <刊名>` 会锁定栏宽（`--width` 被忽略，`--height` 有效）；聚类热图超 3000 行会自动降采样（默认降到 2000 行），用了降采样必须在图注如实注明。

- **B 类：流程图、研究设计框图、机理框架图——用 `academic-figures` 的 `diagram` 或 `--from-mermaid`（纯代码绘制文字，不用 AI 生图工具）**
  - 数据为 JSON 坐标块与箭头（字段 `blocks`：`id,label,sublabel,x,y,w,h,color`；`arrows`：`from,to,label`）。实测 `diagram` 命令约 3.7 秒出图并通过重叠检查。
  - **本机实测踩出并验证过的两个坑（写进提示词防再犯）**：
    1. **块填充颜色**：若直接给深蓝/深绿块色（如 `#0072B2`），引擎默认配深色文字会导致框内文字发暗、副标题看不清（`--verify` 查字与字重叠，查不出字与底色对比度！）。**改用浅色填充 + 深字**：如 `#D6E8F7`（浅蓝）、`#DDF0E4`（浅绿）、`#FBEBD7`（浅橙）。
    2. **画幅比例由坐标跨度决定**：`--height` 参数对 `diagram` 的成图比例不起决定作用（实测传 `--height 3.2` 仍输出 5.39:1 扁长条）；最终比例取决于 `blocks` 的 x/y 坐标跨度。**节点 ≥4 个时排成 2 行折行布局**（如 A→B 上排、C→D 下排），`w` 与 `h` 保持约 2:1 比例（如 `w=3.0, h=1.5`），避免画成横贯页面的一条细带。
  - **严禁用 AI 生图工具直接画含公式/数字/中文标签的正式数据图或机理图**（如 NanoBanana/Midjourney 等，或 `academic-figure-prompt` 技能生成的生图提示词）：它们会产生乱码公式与虚构文字，只可在思路萌芽期画“风格参考草图”，不可作为正式成果图。

- **C 类：不在 48 种预设内的特殊几何/物理场/自定义机理图——直接用代码（matplotlib）轻量绘制（不自建框架，复用本机已有库）**
  - 本机已装 `matplotlib`、`seaborn`、`numpy`、`scipy`、`pymupdf`（无本地 LaTeX）。写独立 `.py` 脚本画，保留脚本供复跑。基础设置遵循最小可靠清单（纯 matplotlib 原生能力，无需装任何新包）：
    - 中文与负号：`font.sans-serif = ["Microsoft YaHei", "SimHei", "Noto Sans SC"]`、`axes.unicode_minus = False`（防 U+2212 变成方块假符号）。
    - 公式预检：所有含 `$...$` 的字符串在出图前先过 `matplotlib.mathtext.MathTextParser('agg').parse(s, dpi=100)`（用 `\geq`、`\leq`，不用简写 `\ge`、`\le`），让错误在画前暴露而非末段崩溃。
    - 几何图形（圆、多边形、角度）：**必须 `ax.set_aspect("equal", adjustable="box")`**——本机实测不设 equal 时，数学上的圆渲染出来是视觉椭圆！
    - 关键标记点（真源、圆心、最优点）：直接引用源数据变量（禁止在循环里写死 `(0,0)`），导出矢量 PDF（`pdf.fonttype=42`）+ 600DPI PNG。
    - 若日后安装了 GitHub 样式包 `SciencePlots`（`pip install SciencePlots -i https://pypi.tuna.tsinghua.edu.cn/simple`），因本机**没有安装 LaTeX**，必须用 `['science', 'no-latex']`（不能裸用 `'science'` 默认 LaTeX 样式，会报错）；不装也完全可用上述原生 `rcParams` 出好图。

- **D 类：探索阶段想快速看懂数据分布——可用 `smart-charts` Skill 出离线交互 HTML**
  - 路径：`D:\WorkBuddyHome\skills\smart-charts__skillhub\`（支持 `--profile` 数据画像与内置事实卡 `plot_stats`，图注数字只允许引用其事实卡中的数值，防图注幻觉数字）。
  - 边界：它产出交互 HTML 而非矢量 PDF，适合探索期交互查看，正式报告排版请回到 A/B 类出 PDF/PNG。

### 2. 所有图的通用交付底线（轻量，几句话）
- **图注自明**：图题与图注写清展示了什么对比、样本量/误差带含义（CI 还是敏感性范围）、单位、颜色编码；不在正文之外另造一套数字。
- **诚实坐标轴**：不随意截断纵轴夸大差异（如确需截断非零起点，必须在图注显式声明）；不为了好看隐去不利数据点。
- **机器查错 + 亲眼终检**：先用工具的退出码（`0`）确认无报错、无文字重叠，然后**必须实际查看最终生成的 PNG 图像**（如有 `ViewImage` 工具就调用它逐张看）确认：图例没挡数据、特殊标记在视窗内可见且位置正确、颜色对比清晰、无乱码与方块字、几何形状比例正确。发现问题回到对应层修改后重出，不将就交付。
