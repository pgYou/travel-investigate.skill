# 输出方式指南（Output Guide）

按优先级判断输出形式，不要跳过检测步骤直接默认用某一种。

## 优先级 1：在线文档

检测方式：用 `grep_mcp_tools` 搜索关键词"腾讯文档"/"tencentdocs"/"企业微信"/"wecom"等，判断当前是否有可写的在线文档 MCP/Skill。

- 若命中 `tencentdocs` 相关能力，先判断目标文档的实际类型再选用对应工具族，两者接口不互通、混用会直接报错：
  - **普通在线文档（Word 文档类型 / doc）**：用 `doc.resolve_document_structure` 先获取文档大纲结构（段落索引、起止字符位置、标题层级），再用 `doc.insert_markdown` / `doc.insert_paragraph_with_text` / `doc.find_and_replace` 等 `doc.*` 系列工具定位插入或编辑。**重要**：一次编辑会导致文档后续所有字符位置整体偏移，多处插入时必须"插入一处→重新调用 resolve_document_structure 核实最新位置→再插入下一处"，不能一次性用旧的位置索引连续插入，否则位置会错位。
  - **智能文档（smartcanvas）**：用 `smartcanvas.get_top_level_pages` / `smartcanvas.find` / `smartcanvas.edit` 等 `smartcanvas.*` 系列工具。若不确定类型，可先尝试 `smartcanvas.get_top_level_pages`，报错提示"file is tencentdoc, not smartcanvas"即说明是普通 doc 类型，需切换 `doc.*` 工具族。
  - 新建文档时若无特殊要求，优先创建智能文档（smartcanvas），排版对 Markdown 兼容更好；但若是在已有的普通 doc 文档基础上追加内容，必须沿用 `doc.*` 工具族，不能强行转换文档类型。
- 若命中企业微信文档相关能力（`wecom-unified`），优先创建智能文档
- 创建/编辑后将文档链接反馈给用户，并告知已支持后续协作编辑

### 在线文档插入真实图片的关键坑（务必遵守）

从小红书等渠道下载的图片文件即使扩展名是 `.jpg`，**实际编码格式很可能是 WebP**（小红书 CDN 特征）。腾讯文档不支持 WebP 直插，插入前必须用 `file 图片路径` 或读取文件头（`RIFF....WEBP`）确认真实格式，是 WebP 就先用 `sips -s format jpeg src --out dst`（macOS）或 Pillow 转码为标准 JPEG，再插入。

`doc.insert_image` 的 `content`（base64）参数受服务端 uint16 长度限制：base64 长度超过约 65535 字符（对应原图约 48KB）会报错 `client codec Encode: head len overflows uint16`。小红书原图很容易超过这个体积，**因此文档配图不能假设"content 参数一定能用"，必须准备两步上传法兜底**：先调 `upload_image`（参数 `image_base64` + `file_name`，上限约 10MB）拿到 `image_id`（有效期约一天），再用 `image_id` 调 `doc.insert_image`；若 upload_image 也失败才降级为直接传 `content`。

可直接复用 [scripts/tencentdocs_image_helper.py](../scripts/tencentdocs_image_helper.py) 中封装好的 `insert_image()` / `webp_size()` / `batch_convert_webp_dir()` 函数，避免每次重新踩坑；等比缩放时从原图（转码前的 WebP）解析真实宽高，避免转码后信息丢失导致比例出错。

### 文本删除/替换的关键坑

`doc.replace_text` 传空字符串 `text=""` 会被服务端判定为"缺失参数"直接报错，**不能用它来"删除一段内容"**。若确实需要清空某段文字，必须传入非空占位符（如单个空格 `" "`），但要注意末尾会留一个空格残渣，且这个残渣本身无法用同样方式二次清除（等于卡在了同一限制上）。因此更稳妥的做法是从一开始就避免"先写错再删除"，而是准确定位后一次性写对。

`doc.list_recent_ai_edits`（用于查询/撤销最近的编辑记录）有两个陷阱：一是返回记录的 `tool_name` 字段**不带 `doc.` 前缀**（如 `insert_html_content` 而非 `doc.insert_html_content`），按带前缀的名字过滤会直接拿到空结果；二是该接口单次 `limit` 上限约 50 且没有 offset/分页参数，一次性写入内容块超过 50 个的长文档，最早的几条编辑记录会被截断查不到。**结论：对长文档不要依赖"撤销最近编辑"来做修正，改用基于内容定位的方案**（`doc.resolve_document_structure` 摸清结构 → `doc.find` 定位 → `doc.replace_text` 精确替换）。

### 文档信息架构原则：链接/引用要随内容插入，禁止先堆后拆

**最容易踩的坑**：为了赶进度，把所有来源链接/引用先集中写成文末的"参考来源"大段落，想着最后再拆分挂回各章节。这个"先堆后拆"的返工成本极高——集中段落一旦写入就是一个不可拆分的大 block，事后要拆分重排，需要经历"定位→尝试撤销（大概率因上面两个陷阱失败）→改用结构分析摸清范围→整段删除（还要面对空字符串删除限制）→逐章节重新插入"的完整链路，比一次做对慢很多倍。

**正确做法**：链接必须在首次生成内容时就跟随其所属的景点/体验/菜品条目一起写入对应章节内（如"来源：《笔记标题》"挂在该条目描述之后），不要等到最后统一处理。若确实需要事后批量调整多处内容位置，遵守"从文档尾部往头部处理"的顺序——先处理最后的章节，这样已完成的操作不会影响尚未处理的前面章节的字符位置索引，比逐次 `doc.find` 重新定位更省调用次数。

**插入时的换行要求（非常重要，务必遵守）**：正文、来源链接、图片三者插入在线文档时，必须是三次独立的段落插入操作（如三次 `doc.insert_markdown` 或 `doc.insert_paragraph_with_text` / `doc.insert_image` 调用），各自成段、前后带换行；严禁把 `正文\n来源链接\n图片` 拼接成一个字符串通过一次调用写入——那样在腾讯文档里会渲染成挤在一起、缺少段落间距的效果，观感上等同于"堆在一行"。

`doc.resolve_document_structure` 的 `offset`/`limit` 是按"顶层节点数组"分页（第几个节点开始、取多少个），不是按字符位置跳转；想直接跳到文档中间某段内容，传大的字符位置值不会生效，需要用 `offset`（节点序号）配合 `limit` 翻页找到目标区域。

## 优先级 2：单文件自包含 HTML（默认兜底）

当没有可写在线文档渠道，或用户明确要求本地文件时使用。

使用 [assets/report_template.html](assets/report_template.html) 作为骨架：
- 模板已内置响应式排版、区域折叠导航、来源角标等样式，纯 HTML+CSS+少量 JS，不依赖任何外部 CDN 资源，双击即可离线打开
- 将调研内容按模板中的占位注释替换（模板内有 `<!-- SECTION: xxx -->` 标记指引替换位置）
- 图片使用真实来源的外链 `<img src="https://...">`，不要转 base64（避免文件过大且无必要）
- 生成后的文件命名建议：`{目的地}旅游调查.html`，写入用户工作区根目录或用户指定目录
- 生成完成后使用 `display_download_links` 工具给用户提供下载链接（若在受限的下载场景），或直接告知本地路径

## 不推荐/不主动使用

- **PDF**：仅在用户明确要求"PDF"时才转换生成（可复用生成好的 HTML 通过 pdf 相关 skill 转换）
- **Markdown 单文件**：仅作为极简场景兜底或用户明确要求时使用，不作为默认交付形态，因为排版能力弱、无法很好呈现图片和多级结构

## 通用要求

无论哪种输出形式，都必须保留：
- 清晰的多级标题结构（对应 `document-structure.md` 的大纲）
- 每条信息的来源标注（链接或来源类型说明）
- 真实图片链接（找不到则留空，不编造）
