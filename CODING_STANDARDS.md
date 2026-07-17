# 编码与文档编写规范 (Coding & Documentation Standards)

本文档定义了本项目中的开发及文档编写规范。

## 技能文档规范 (SKILL.md Standards)

### 相对路径引用规范

在编写技能说明文档（`SKILL.md`）时，如需引用技能（SKILL）目录内的相关脚本、模板、例程或其他辅助文件，应遵守以下相对路径引用规范：

- **禁止添加 `./` 前缀：** 引用相对于 SKILL 路径的文件时，**不得**使用带有 `./` 开头的形式（如 `./scripts/helper.py` 或 `./examples/template.py`）。
- **理由：** 前缀 `./` 在很多命令行或解析上下文里代表当前工作目录（Workspace Root）。添加 `./` 容易误导 AI Agent，使其错误地认为可以直接在工作区根目录下定位或执行该路径，从而导致运行错误或查找失败。
- **正确做法：** 直接书写以 SKILL 根目录为起点的相对路径（例如 `scripts/helper.py`、`examples/template.py`）。
