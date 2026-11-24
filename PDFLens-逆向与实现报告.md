# PDFLens：Adobe Acrobat 静态逆向与独立实现报告

## 1. 目标与边界

任务使用 REA 和 Craft Anything 对本机 Adobe Acrobat 进行只读静态分析，并独立实现 Windows 桌面 PDF 阅读器 MVP。

- 不执行或修改 Adobe 目标文件，不复制 Adobe 专有代码。
- 不分析或绕过授权、激活、登录、DRM、加密或文档保护。
- 导出表、资源表和反汇编只证明静态文件中存在相应声明或指令，不证明运行时一定加载或调用。
- 新软件仅使用公开 PDF 标准、开源引擎和独立编写的源码。

## 2. 固定样本

| 文件 | 大小（字节） | SHA-256 |
|---|---:|---|
| `Acrobat.exe`，版本 26.3.22110.0 | 7,100,376 | `7ED4B568A2F46E1DC5607C78AF95C3B05B1FEAAD0B85499783F14BE45A4804BC` |
| `Search.api` | 601,048 | `eee083fbefb182da48bcbb780b2f73a9d738598fb0f103791d3da6f273d15e29` |
| `Annots.api` | 13,882,840 | `c3afb7cffbda2e45097534a84085ecd3633e378c52a221d2e198381fdcb78bc1` |
| `AcroForm.api` | 20,630,488 | `740f9adf23afe6803fcd99548c9bd48211bac4499c27c1658fa4639ae3814d7c` |
| `PDDom.api` | 516,568 | `bd5138babf2c685253175d6bae21791716f2dcd0a7d2e3dab9e6d0c76444bef1` |
| `pdfport.dll` | 1,118,680 | `57200dae616f2eb0845ef8439a76f3e765bcace8979addd7d66f33895581c426` |

主程序为 PE32+ / AMD64。此前 PowerShell Authenticode 检查返回有效状态，签名者为 Adobe Inc.；REA 的证书结构证据为 `ev_9942362c34f3a044ae65a4a9b64a3f3987c034d7cfb88dadc83a1869ced34eb2`。证书表结构分析与 Windows 签名状态检查是不同层次的证据。

## 3. 静态分析发现

### 3.1 搜索模块：直接观察

`Search.api` 有 44 个导出，包括：

- 索引：`ixCreateIndexEx`、`ixOpenIndex`、`ixCloseIndex`、`ixIndexWord`、`ixIndexWordSpecial`。
- 会话：`ixStartIndexingSession`、`ixEndIndexingSession`、`ixStartRetrievalSession`、`ixEndRetrievalSession`。
- 查询：`ixProcessQuery`、`ixNumHits`。
- 结果：`ixRetrieveRecordData`、`ixVectorCurrentHit`、`ixVectorNextHit`。

Craft Anything 证据：`ev_02d988494cb91ae8bb2af9c35b9a935b31eda0ab9db20013e7945e443b5bfa16`。REA 导出视图证据：`ev_cf0404ff7537b90f0f4c923c31565d54d7a4891370ef35e0b6ef5902942030d7`。

### 3.2 插件入口：直接观察

`Search.api!PlugInMain` 的导出地址为 `0x2a301380`。按地址反汇编得到：

```asm
mov    (%r9),%rax
mov    %rax,0x822e6(%rip)
mov    0x8(%r9),%rax
mov    %rax,0x822e3(%rip)
mov    $0x20000,%eax
cmp    %eax,%ecx
cmovb  %ecx,%eax
mov    %eax,(%rdx)
lea    0x18(%rip),%rax        # 0x2a3013c0
mov    %rax,(%r8)
mov    $0x1,%eax
ret
```

直接结论仅限该指令范围：入口保存宿主结构前两个字段，将 `ecx` 与 `0x20000` 的较小值写入 `rdx` 指向的位置，将 `0x2a3013c0` 写入 `r8` 指向的位置，并返回常量 `1`。

Craft Anything 证据：`ev_037855afc74e5cfb69ef7480fc2d9dfb3444f7098612c7bfe5273e248b73fff8`。先前符号名限定的 objdump 调用为空，不代表函数不存在；按导出地址读取解决了空匹配问题。

### 3.3 模块化架构：推断

`Search.api`、`Annots.api`、`AcroForm.api` 和 `PDDom.api` 是独立 PE 文件，并都声明 `PlugInMain`。这支持“统一插件入口、按功能拆分模块”的架构推断。

对应证据：

- `Annots.api`：`ev_e40ca22710958e1d542fca1f7f2bbab26177d763698c0f8b46e8efbea990bd73`。
- `AcroForm.api`：`ev_af7eb2e658ba02b0175d92c19cd993ac85dc1b5afc332400fffe5069b3e91108`。
- `PDDom.api`：`ev_7635d64097d959659f8537570cb0290b2ff3898c4e73d43b3add44e896fc24b8`。

实际加载顺序、宿主 ABI、参数结构和运行时调用关系仍未验证。

### 3.4 PDFPort 生命周期：直接观察

`pdfport.dll` 导出 `PDFPortGetVersion`、`PDFPortInitialize` 和 `PDFPortTerminate`，呈现版本查询、初始化和终止接口。参数及内部行为未分析。

证据：`ev_4887955e1ec1e6f94909345fde3f6620f1d757d05595baec517149ce1d64df56`。

完整 Craft Anything 报告见 `Acrobat-静态逆向报告.md`；REA 原始证据已导出为 `rea-evidence.json`。

## 4. 独立实现架构

| 能力 | 独立实现 |
|---|---|
| 桌面界面 | Python 3.11、PySide6 / Qt Widgets |
| 页面渲染 | pypdfium2 / PDFium，启用注释绘制 |
| 文本与搜索 | PDFium TextPage；大小写不敏感匹配、每页命中计数、摘要和定位 |
| 目录 | pypdf 读取 outline，树形展示并跳转 |
| 缩略图 | PDFium 小比例渲染，点击跳转 |
| 注释与表单 | pypdf 只读读取 `/Annots`、`/Contents`、`/Subtype`、`/FT`、`/V` |
| 图片转 PDF | img2pdf 按列表顺序嵌入图片；Pillow 处理透明图片兼容；JPG 原始数据直接嵌入 |
| PDF 页面工具 | pypdf 合并、提取、删除、旋转；源文件读入内存以避免同文件句柄占用；临时文件原子替换 |
| PDF 转图片与打印 | PDFium 渲染后导出 PNG/JPG；Qt PrintSupport 绘制到系统打印设备或 PDF |
| 分发 | PyInstaller onedir，保留 Qt 动态库和第三方许可证 |

核心模型位于 `app/pdf_document.py`，主界面位于 `app/pdf_reader.py`；图片转换位于 `image_to_pdf.py` 和 `image_to_pdf_dialog.py`，PDF 工具位于 `pdf_tools.py` 和 `pdf_tools_dialog.py`。没有导入、链接或调用任何 Acrobat 模块。

## 5. 已实现功能

- 打开普通未加密 PDF，显示页数和文件名标题。
- 页面渲染、上一页/下一页、页码跳转。
- 适应宽度、适应页面，以及 50%–400% 固定倍率缩放；90° 步近视图旋转和 F11 全屏阅读。
- 全文搜索、每页命中次数、文本摘要、结果点击定位；可复制当前页文本。
- 目录树、缩略图、注释和 AcroForm 字段只读查看。
- PDF 工具：多文件排序合并、按 `1-3,5` 页码提取、删除指定页、90/180/270° 旋转指定页。
- PDF 转图片：按页码范围导出 PNG 或 JPG，支持 0.5–4.0 倍渲染，已有图片不覆盖。
- 打印：通过系统打印对话框打印全部或指定页，也可在验证时输出到 PDF。
- 最近文件：记录最近 8 个文档，可清空；测试和 smoke test 使用独立设置，不污染真实记录。
- 图片转 PDF：支持 JPG/JPEG、PNG、BMP、TIFF、WebP，多选合并、列表及拖动排序、移除和清空。
- 页面模式支持原始尺寸（96 DPI）与 A4 适应页面（10 mm 边距），保持比例并居中；JPG 直接嵌入，避免重复有损压缩。
- 输出前显示保存路径，覆盖已有 PDF 前明确确认；临时文件写入成功后原子替换，失败不保留半个 PDF。
- 保存修复：如果输出正是 PDFLens 当前打开的 PDF，新文件生成完成后先释放旧文档，再替换并重新打开，解决 Windows `WinError 5 拒绝访问`；外部程序占用或目录权限不足时显示明确处理建议。
- 损坏文件友好报错；加密 PDF 明确拒绝，不尝试破解。
- 快捷键：Ctrl+O、Ctrl+I、Ctrl+M、Ctrl+P、Ctrl+R、Ctrl+F、Ctrl+Shift+C、F11、PageUp、PageDown、Ctrl++、Ctrl+-。

## 6. 运行与构建

### 直接运行分发版

运行 `dist/PDFLens/PDFLens.exe`，通过“打开”选择 PDF；也可把 PDF 路径作为第一个命令行参数。点击“图片转 PDF”或按 Ctrl+I 转换图片；点击“PDF 工具”或按 Ctrl+M 使用合并、提取、删除、旋转和 PDF 转图片。打印位于“文件”菜单，最近文件、视图旋转和文本复制也可通过菜单使用。目录内附带 `interoperability-demo.pdf`。

### 从源码运行

在项目根目录使用 Windows PowerShell：

```powershell
uv venv .venv --python 3.11
uv pip install --python .venv/Scripts/python.exe -r app/requirements-dev.txt
.\.venv\Scripts\python.exe .\app\pdf_reader.py
```

### 测试与构建

```powershell
cd app
$env:QT_QPA_PLATFORM = "offscreen"
..\.venv\Scripts\python.exe -m pytest -q tests
cd ..
.\.venv\Scripts\python.exe .\app\build.py
```

精确依赖版本见 `app/requirements.lock.txt`。

## 7. 验证结果

最终测试命令结果：

```text
..........................                                               [100%]
26 passed in 6.43s
pytest_exit=0
```

覆盖：原有阅读、图片转换和同名覆盖保存；新增页码解析、合并顺序、指定页提取/删除/旋转、禁止删除全部页、PNG/JPG 导出、防覆盖、同文件读写释放、三个工具对话框，以及最近文件、文本复制、适应页面、视图旋转和打印到 PDF。测试还修复了 Qt 对话框退出清理问题，最终测试进程退出码为 0。

打包程序另执行三项真实 smoke test：

```text
QT_QPA_PLATFORM=offscreen PDFLens.exe --smoke-test interoperability-demo.pdf
reader_smoke_exit=0

QT_QPA_PLATFORM=offscreen PDFLens.exe --smoke-image-test
image_smoke_exit=0

QT_QPA_PLATFORM=offscreen PDFLens.exe --smoke-tools-test
tools_smoke_exit=0
```

第二项在打包程序内生成 JPG 与透明 PNG，按 A4 模式合并为 PDF 并打开，随后在旧 PDF 仍由 PDFLens 占用时以相反图片顺序覆盖同名输出并重新打开，验证转换依赖、运行库和同名覆盖保存修复均已完整进入分发包。第三项创建并合并两个 PDF，打开合并结果，覆盖同名输出旋转第一页并检查 `/Rotate`，导出两张 PNG，最后通过 Qt PrintSupport 打印为新的三页 PDF。

另使用 Windows 原生窗口抓取 `PDFLens-界面.png`、`PDFLens-图片转PDF.png` 和三张 `PDFLens-PDF工具-*.png`，确认主界面新增入口、中文工具栏、缩略图、页面，以及合并、页面处理、PDF 转图片三个页签的输入框、选项、输出路径和执行按钮均显示正常，无控件重叠或中文乱码。

分发目录包含 376 个文件，总计 165,600,532 字节；包含 `Qt6PrintSupport.dll`、许可证目录、第三方说明和测试 PDF。`PDFLens.exe` 的 SHA-256 为：

```text
46FF19CFE2AC3B58B4AF2BF85072351BC2D157D136FDF9B243D823EE98529C71
```

## 8. 已知限制

- 这是 MVP，不是 Acrobat 功能或兼容性等价实现。
- 未进行运行时插件跟踪；宿主 ABI、加载顺序和实际调用关系未知。
- Ghidra/Java 自动安装曾因网络超时失败，未使用反编译器；当前结论来自 PE 静态解析和地址级 objdump。
- 主程序大型导入表未逐项整理，`Annots.api` 大型资源结果未解码，相关运行时行为不作结论。
- 不支持加密/密码文档、DRM、注释编辑、表单填写与提交、数字签名验证、OCR、PDF JavaScript 或文档保护绕过。
- PDF 工具按整页处理，不编辑页面内容；提取/删除不会完整保留原文件的全部文档级目录和结构信息；合并表单时使用 `documentN` 前缀避免同名字段冲突。
- PDF 转图片是页面渲染导出，不是提取 PDF 内嵌原始图片；JPG 使用质量 95，会有有损压缩。
- 页面工具把源 PDF 读入内存以避免 Windows 同文件句柄占用，超大文档会占用相应内存；搜索、缩略图、图片转换和导出当前同步执行，可能阻塞界面。
- 打印已通过输出 PDF 验证，尚未对各种实体打印机、驱动和纸张组合做兼容性认证。
- 透明图片会展平到白色背景；多帧 TIFF/WebP 每个输入文件只取第一帧，不会自动展开为多个页面。
- 搜索以页为导航单位，未绘制精确命中矩形；部分扫描 PDF 没有可提取文本。
- 未做跨版本、跨平台或大型真实文档兼容性认证；构建目标仅为 Windows x64。

## 9. 第三方许可

PySide6 按 LGPLv3 使用未修改动态库，采用 onedir 分发；pypdfium2 为 Apache-2.0 / BSD-3-Clause，PDFium 为 BSD 风格许可；pypdf 为 BSD-3-Clause；img2pdf 为 LGPLv3，Pillow 为 MIT-CMU，pikepdf 为 MPL-2.0，lxml 为 BSD-3-Clause。分发目录的 `licenses` 和 `THIRD_PARTY_NOTICES.txt` 保存对应文本与说明。PDFium 依赖许可可能随版本变化，再分发前应重新核对。
