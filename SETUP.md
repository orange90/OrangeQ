# 知乎选题雷达 · 首次使用

解压后将整个 orangeq 文件夹放到 Codex 的 skills 目录，下一轮说「用 $orangeq 检查依赖，按需补装，帮我找今天可以答的问题」。复制文件不会执行程序。可用 Python 3.10+，无第三方 pip 依赖。以下路径相对于 Skill 目录，示例适合 macOS。

## 依赖

- python3 scripts/deps.py 只检查。依次查找 CODEX_HOME/skills（默认 ~/.codex/skills）和 ~/.agents/skills。发现已有 SKILL.md 就复用，不覆盖、不升级。并列显示本机 CLI 和环境变量是否存在，不能代替授权验证。
- 用户授权后由 Codex 执行 python3 scripts/deps.py --install zhihu 。还要用飞书时执行 python3 scripts/deps.py --install zhihu feishu 。只装缺失的 zhihu、lark-shared 和 lark-drive，安装到当前用户。安装器把官方知乎 0.8.1 和 larksuite/cli 固定提交的 SHA-256 写在 scripts/deps.py 内，校验失败即停，不执行下载包。用户只用本地笔记时跳过此步。
- 安装后直接读取新 SKILL.md，按各自初始化规则运行，客户端发现新技能可能要到下一轮。知乎用 bash <实际知乎Skill目录>/scripts/run.sh status，获准安装 CLI 后运行同目录 scripts/setup.sh，再次 status；把返回的 binary_path 通过 ZHIHU_CLI 传给 radar.py。已有可用 CLI 时无需重复安装。CLI 依赖单独检查，更新现有软件需用户同意。用户在官方流程中完成授权。
- 飞书按 lark-shared 和 lark-drive 规则，只需要用户身份的云文档搜索。若缺可执行文件，用户同意后通过 npm install -g @larksuite/cli@1.0.101 安装，再按官方配置与最小权限登录流程授权。已有登录态直接用。不要给 bot 管理权限。
- 不把密钥写入提纲、命令、看板、Skill 或对话。Notion、flomo 优先用已连接的宿主工具，或由本机凭据管理工具向子进程提供 NOTION_TOKEN、FLOMO_MCP_TOKEN。无需安装专用 Skill。Notion 使用 https://api.notion.com/v1/search，限集成可见页面标题。flomo 使用 https://flomoapp.com/mcp 的 memo_search，使用 MCP Token，不能用写入用的 Webhook。两者只读，账号授权要由用户完成。

## 找笔记

python3 scripts/notes.py "关键词一" "关键词二" 默认在 ~/Documents/obsidian、~/Documents/Codex、~/WorkBuddy 搜索。只查本层起六级内的文本笔记，每根最多 2400 个文件，每文件前 48000 字符，排除隐藏目录、记忆归档目录、密钥文件等。每源最多留 12 条。--dir 可重复指定其他 Markdown、TXT、Org、SRT 导出目录；用 --source 选择根和已获准的云来源。每次替换当日 notes.json，完整一轮应在一个命令中列出所需来源。例如

```sh
python3 scripts/notes.py "读书笔记" "知识管理" --source obsidian --source codex --source workbuddy --source feishu --source notion --source flomo
```

每个启用的云服务会收到上面列出的通用关键词，勿用客户名、私密原句。对话、全文不随搜索发送。已建立宿主连接时，也可用对应只读搜索工具取最少必要信息，再用 --import-json 传入只含下列结构的临时文件。不要将同一来源同时配置成 API 与导入。不要把凭据放在链接里。

```json
{"notion":[{"title":"页面标题","snippet":"已核实的摘录","url":"https://www.notion.so/页面ID"}],"flomo":[],"其他笔记":[]}
```

notes.json 保存本机检索命中和状态，敏感内容仍需人工复核。对每道题，除原证据外可在 evidence 增加 {"note_index":0,"match":"对应 name","source":"对应 kind","note":"为何相关"}。不要把参考文章的观点当作作者本人的观点。复搜后重新映射引用。读取失败或未连接就跳过该来源，保留其他结果。看板只嵌入选用的标题、链接、人工注释和各来源状态，仅供本机使用。

## 可选数据与浏览器

- 飞书知识库用 `--source feishu_wiki --wiki-space "空间名"`，需有知识空间列表和文档搜索权限。
- 完成 fetch 后，运行 `python3 scripts/radar.py recommend` 追加知乎推荐。完成笔记检索后，用 `python3 scripts/knowledge.py "公开关键词"` 追加个人知识库文档。用 `python3 scripts/radar.py observe 题号` 复查候选问题总数。需要知乎开放平台相应权限和免费额度。使用已配置的 ZHIHU_ACCESS_SECRET，或经同意在 macOS 加 --use-cli-keychain。
- 在 Codex 内完成选题时默认打开固定看板。独立脚本遇到 HOST_OPEN_REQUIRED 会交由宿主打开，终端用户可直接打开打印出的文件。在线查看知乎问题页另需 Computer Use 授权。
