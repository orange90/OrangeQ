# 知乎选题雷达 · Zhihu Topic Radar

**你这周反复改了三次的东西，知乎上有没有人正好在问？**

这是一个给知乎创作者用的 Codex Skill。它从工作文件、笔记和你写过的回答里找素材，再去知乎找具体问题。你可以在本地 Dashboard 比较相近问题、核对旧观点、修改约 200 字的提纲，最后导出 Markdown。

比如你把周会模板改了三版。搜索“会议纪要”能找到很多写作教程，而你手里最有说服力的材料，可能是同一条待办改写前后的差别。看板把这份材料和相关问题放在一起，方便你判断值不值得写。

![演示看板，左侧比较候选问题，右侧显示回答增长、旧观点、关联材料与可编辑提纲](docs/dashboard.png)

> 两张截图都来自实际运行的离线演示。题目、笔记、观点和统计数字均为虚构。真实运行需要你授权相应的数据源。项目独立开发，不代表知乎官方，不自动发布回答。

## 先试一下 · 无需账号

下载仓库并解压，在包含 `SKILL.md` 的目录运行以下命令。需要 Python 3.10 或更高版本。

```sh
python3 scripts/demo.py
```

在浏览器里打开命令打印的 `radar-demo.html`。这个示例不联网、不扫描工作区，使用与正式看板相同的页面模板。演示中的收藏、编辑只在当前页面有效。已有同名文件时，可以加 `--output second-demo.html` 换一个文件名。

1. 按 **24h 净增** 排序。示例中第一题从 21 个回答增至 33 个，显示 +12。
2. 在材料来源里选择 **Obsidian**，找到关于读书卡的问题。
3. 点击 **加入待写**，把开头改成自己遇到的场景，再点 **导出待写清单**。导出的 Markdown 会保留修改后的文字。

![按 Obsidian 筛选并加入待写后的看板](docs/dashboard-saved.png)

## 安装到 Codex

目前主要在 macOS 上验证。完整流程需要支持 Skill 的 Codex、Python 3.10+ 和系统时区数据。Python 脚本仅用标准库。在线检索还需要相应的账号和 CLI。其他操作系统未做端到端验证。

缺少 Python 的 macOS 用户可以用 Homebrew 安装，执行 `brew install python`。用 `python3 --version` 确认版本。

**方法一 · 让 Codex 安装。** 复制当前仓库的 GitHub 地址，粘贴给 Codex。

> 请将这个 GitHub 仓库根目录的 Skill 安装为 zhihu-topic-radar。先检查依赖，只补装我同意启用的来源。安装完先打开离线演示，不读取我的私人资料。

**方法二 · 手动安装。** 从本页 **Releases** 下载 `zhihu-topic-radar.zip`，将解压出的 `zhihu-topic-radar` 文件夹放入 Codex 的 skills 目录。也可以用 **Code → Download ZIP**，把解压出的根目录改名为 `zhihu-topic-radar`。确认目录内直接包含 `SKILL.md`，在新对话中调用。

```text
用 $zhihu-topic-radar 检查依赖。只看我指定项目最近五天的工作记录，
再结合我的知乎旧回答和热榜，选三道今天最值得回答的问题。
每题列出旧观点出处、我能补的案例和约 200 字提纲。生成并打开看板。
```

也可以在解压后的仓库根目录执行下面的命令，仅复制 Skill 运行文件。如果目标目录已存在，命令会停止，保留原版本。

```sh
(
  set -eu
  dest="${CODEX_HOME:-$HOME/.codex}/skills/zhihu-topic-radar"
  mkdir -p "$(dirname "$dest")"
  mkdir "$dest"
  cp -R agents assets scripts SKILL.md SETUP.md LICENSE "$dest/"
  python3 "$dest/scripts/deps.py"
)
```

首次运行会检查依赖。复制文件不会执行安装脚本。经同意后，安装器仅补装缺失的知乎或飞书 Skill，按固定 SHA-256 校验官方包。CLI 安装、升级和账号登录分别处理。已有版本不会被覆盖。详见 [首次配置与依赖说明](SETUP.md)。

## 选择数据源

可以只用一个项目试跑。未连接知乎时仍能搜索本地笔记、提炼选题方向；真实问题、热榜和个人旧回答需要知乎授权。

| 来源 | 如何接入 | 实际读取范围 |
| --- | --- | --- |
| 知乎 | 请 Codex 检查 `zhihu` Skill，按[知乎开放平台](https://developer.zhihu.com/)流程登录。可用 `ZHIHU_CLI` 指定已验证的可执行文件 | 一页最多 50 条本人回答摘要、热榜和每词最多 10 条搜索结果。按问题 ID 合并，排除近期同标题回答 |
| Codex | 指定项目目录。可用 `RADAR_WORKSPACE` 设置工作根，用 `CODEX_HOME` 指向 Codex 数据目录 | 项目产出和匹配该项目的本地会话用户消息。每个会话最多取首条和末五条，不采集模型推理及工具日志 |
| Obsidian | 将 `OBSIDIAN_VAULT` 指向本地库，或用 `--dir` 指定子目录 | 搜索文本文件名与内容片段，无需 Obsidian 插件 |
| WorkBuddy | 用 `WORKBUDDY_DIR` 选择工作目录 | 搜索工作成果，跳过隐藏目录，不读取账号数据库或聊天记录 |
| 飞书 | 按[飞书 CLI](https://github.com/larksuite/cli)配置应用并授予用户身份的文档搜索权限。首次用 `lark-cli config init`，再按 CLI 提示登录 | 用 `drive +search` 读取标题、搜索摘要和原文链接，不搬动文件 |
| Notion · 实验性 | 连接宿主 Notion 工具，或创建有读取权限的集成，向它共享选定页面，由本机凭据管理器注入 `NOTION_TOKEN` | [Search API](https://developers.notion.com/reference/post-search) 按可见页面标题查找，不做正文全文搜索 |
| flomo · 实验性 | 连接[官方 MCP](https://help.flomoapp.com/advance/mcp/)，或使用 MCP Token 注入 `FLOMO_MCP_TOKEN`。写入用的 Webhook 不适用 | 只调用笔记搜索工具 `memo_search`，不写笔记 |
| 其他笔记 | 将笔记导出到专用目录，或按 [JSON 格式](SETUP.md)导入已授权连接器的结果 | 支持 Markdown、MDX、TXT、Org、SRT。图片和 PDF 不做 OCR |

例如只查一个读书笔记目录，或明确选择飞书与 Obsidian。下面的变量由你设置为本机目录。运行在线命令前，确认关键词可以发给相应服务。

```sh
python3 scripts/deps.py
python3 scripts/notes.py "读书卡" --dir "${NOTES_DIR:?请先指定笔记目录}"
python3 scripts/notes.py "会议纪要" --source obsidian --source feishu
```

每次 `notes.py` 都会替换当日笔记候选。需要合并多个来源时，在同一次调用里指定。每个来源最多保留 12 条，页面状态区显示的是保留数。

## 一次实际试跑

一次 macOS 试跑中，Skill 索引了 **28 份工作文件、23 条用户消息**，参考 **48 条知乎回答摘要**，结合 30 道热榜题和 6 组检索词，合并得到 **47 道候选，最后选出 6 道**。这里仅保留汇总数字。之后单独验证了飞书、Obsidian、Codex 和 WorkBuddy 检索。Notion 与 flomo 仅用模拟响应验证，尚未完成真实账号联调。

当两道题都能用同一份素材时，优先检查手上证据能回答哪一题。比如一段拆解动画可以直接说明一种结构的工作原理，另一题却要求比较两类设备。后者即便浏览更多，也会标为“需补素材”。

### 结果怎么产生

- **脚本** 采集候选、核对引文是否在旧回答摘要里、保存快照并渲染页面。
- **Codex** 负责判断关联性、比较同题样本、区分原有观点与新建议、撰写提纲。单独运行 `fetch` 不会自动写好推荐。
- **回答增速** 取问题页两次观测总数之差。6、24、72 小时窗口允许一小时偏差。第一次采集显示“待观察”。搜索命中数、热榜名次、近期样本数都不会当作净增。不会自动启动定时任务。
- **看板** 每次生成固定入口和按日期存档的 HTML。可通过 `RADAR_HOME` 指定私有输出目录。收藏和编辑保存在本机浏览器，切换浏览器或文件位置可能不可见。重要内容先导出。

## 隐私、安全和费用

真实看板包含本地文件位置、笔记标题、原文链接和个人观点。**请勿把真实 HTML、运行目录、聊天记录或密钥提交到 GitHub。** 公开演示请用 `scripts/demo.py`。本地筛选会忽略部分敏感项，仍需人工检查。

脚本不会把整个笔记库上传到知乎。在线检索向选定的平台发送关键词，Codex 阅读的内容受你所用宿主和模型的数据政策约束。建议使用专门的素材目录，按需授权。项目没有独立的模型服务，Codex 和第三方服务的费用与配额取决于你的账号。遇到限流或授权失败请检查账号再重试，不会自动绕过权限。

## 常见问题

- **安装后找不到 Skill**　检查目录是否多套了一层，重新开一个 Codex 对话，运行 `python3 scripts/deps.py` 区分缺少 Skill 和缺少 CLI。
- **某个来源没有内容**　检查来源状态、共享范围和关键词。用 `--dir` 指定一个小目录验证。未授权与零匹配是两种状态。
- **怎么更新或卸载**　用新版替换 Skill 目录，或移除该目录。独立安装的 CLI、账号授权、输出和浏览器数据不会随之删除。
- **如何验证修改**　运行 `python3 -m unittest discover -s tests` 做离线测试。详细执行流程见 [SKILL.md](SKILL.md)。

[MIT License](LICENSE) · [安全反馈](SECURITY.md)
