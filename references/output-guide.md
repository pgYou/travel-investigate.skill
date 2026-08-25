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
