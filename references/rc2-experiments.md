# RC2 原型、后端研究与实机测试计划

原型代码位于 `prototypes/`，单独执行 `python -m unittest discover -s tests -p test_prototypes.py -v`。生产 CLI、manifest 和包安装接口沿用现有支持范围。

| 条目 | 原型与执行计划 | 后续放行证据 |
| --- | --- | --- |
| #4 | Decimal 转换覆盖 mm、m、in、ft。实行全部单位双向转换、异常量、旧 mm manifest 回归。 | 新 schema 的 model units、纸空间比例、尺寸实测、DXF/DWG 跨单位读回。现行 manifest 仍使用 mm。 |
| #5 | 合成 ANSI31/ANSI32 HATCH，各有外环与两个岛。旋转中文 TEXT、ELLIPSE、SPLINE 与另一个原生 MLEADER DXF 探针分开回读。 | AutoCAD DWG 保存重开、原生对象编辑、图层／字体和 PDF 显示一致。复杂循环和不同版本渲染仍需扩展。 |
| #6 | 用本地生成的矢量 PDF 检查仿射变换、线段、Bézier、文字坐标，再按人工控制点配准并输出双色 SVG。 | 对真实样本处理旋转、递归表单、裁剪、字体与扫描页，配准残差经第三个控制点核验。原型输出标记未处理的内容。 |

## 多版本后端研究

Autodesk 文档给出了版本专属 ProgID，例如 AutoCAD 2024 的 `AutoCAD.Application.24.3`。反馈证明专属 CLSID 也可能被映射到其他可执行文件。未来先核对该 ProgID 的 LocalServer32、实际版本与进程，再在 2023/2024/2027 同机验证注册冲突、空 ROT、错误 ROT、并行文档和保存重开。RC2 仍使用现有安全拒绝及 DXF 手动交付。 [Application Object](https://help.autodesk.com/cloudhelp/2024/ENU/AutoCAD-ActiveX-Reference/files/GUID-0225808C-8C91-407B-990C-15AB966FFFA8.htm)

Core Console 可从已知版本的安装路径启动，通过 `/i` 打开隔离副本并用 `/s` 执行脚本。它不能复用桌面 ActiveX 编辑验收。下一步需固定程序版本，验证许可证与隔离目录、允许的脚本命令、无界面 DWG 保存和中文路径、对应 PC3/CTB 及 PDF 重打校验。没有实机证据前不加入自动路由。 [AutoCAD Core Console](https://help.autodesk.com/cloudhelp/2026/ENU/AutoCAD-Core-Console/files/AUTOCAD_CORE_CONSOLE.html)

## 质量门槛

发布需要 Windows/Linux 测试矩阵、安装回滚、目标 AutoCAD 2024 的 495 实体 A1 两条验收路径、真实多版本共存、源码与 wheel 哈希一致。每个实机测试保留原 DWG、原始 PDF、标准化 PDF、DXF 回读和失败日志。原型测试、合成基准及替代版本实机各自记账。
