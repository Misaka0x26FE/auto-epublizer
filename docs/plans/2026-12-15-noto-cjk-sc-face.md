# 2026-12-15 · Noto CJK SC 字面选择修复

状态：已完成（见本文件所在提交）

## 问题

生成封面使用 PyMuPDF 加载字体。`pymupdf.Font(fontfile=...)` 对 TTC/OTC 只读取默认字面；
Noto CJK 集合的默认字面是 JP，导致设计层中文实际使用 JP 字形。仅检查字体路径或家族名称
不足以发现该问题，必须在运行时核对加载到的字体名。

## 修复

1. 新增 `auto_epublizer.font_faces`：按字体名称表定位 SC 字面，并把 TTC/OTC 的目标字面
   提取为独立字体缓冲；字面索引由名称表动态决定。
2. 封面自动发现优先 Noto Serif CJK SC 独立字体或 TTC/OTC 的 SC 字面；显式 TTC/OTC 缺少
   SC 字面时直接报错。
3. `_Measurer` 用提取后的字面加载 PyMuPDF 字体，并运行时核对实际字体名与所选家族。
4. `cover-generated.json` 记录字体契约版本、SC 字面索引与家族；旧记录在 build 时重绘一次，
   避免继续复用 JP 字面成品。
5. `doctor --json` 的 `cover-fonts` 显示实际字面索引与家族。
6. 更新封面双语指南与第三方许可证表。

## 验证

- 合成 TTC 回归：SC 位于非默认索引时按名称表选中；缺 SC 字面报错；单字体文件索引为空。
- 封面集成回归：登记包含 SC 家族；旧字体契约记录触发构建期重绘。
- 本机 Noto Serif CJK TTC 实测：名称表选中 index=2，PyMuPDF 运行时字体名为
  `Noto Serif CJK SC Regular`。
- 全量 `pytest`：1647 passed / 4 skipped。
- Ruff lint / format 与 i18n 检查通过。
