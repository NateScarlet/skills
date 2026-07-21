# 编码与文档编写规范 (Coding & Documentation Standards)

本文档定义了本项目中的开发及文档编写规范。

## 技能文档规范 (SKILL.md Standards)

### 相对路径引用规范

在编写技能说明文档（`SKILL.md`）时，如需引用技能（SKILL）目录内的相关脚本、模板、例程或其他辅助文件，应遵守以下 markdown 标准相对链接规范：

- **首次说明使用 markdown 相对链接：** 对引用的辅助文件**仅在第一次提及或说明时**使用 markdown 相对链接格式：`[basename](relative/path)`，例如 `[helper.py](scripts/helper.py)`、`[template.py](examples/template.py)`。
- **理由：** markdown 相对链接是文件系统无关的标准引用方式，GitHub 等平台会自动渲染并可点击跳转。链接路径相对于 SKILL.md 文件自身所在目录，不依赖工作目录，不会被 Agent 错误解析。
- **后续引用使用文件名（basename）：** 在第一次指明完整路径后的所有后续提及、说明、代码块及命令行示例中，**均仅使用文件名 basename**（例如 `helper.py`、`template.py`）。

## 脚本空结果处理规范 (Empty-Result Convention)

脚本在产生空结果（无匹配项、无冲突等）时，应遵循以下模式：

1. **明确说明结果：** 清楚说明什么为空（例如 "No matching review comments found."）
2. **说明可能原因：** 指出该操作常见的空结果原因
3. **建议下一步操作：** 提供具体的可执行下一步建议

