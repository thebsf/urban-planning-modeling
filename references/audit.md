# 工具、复查与交付

## 快速运行

从技能根目录运行，输出换成项目工作区中的**新路径**。以下为 PowerShell 示范，先确认 Python 和 Blender 位于 PATH，或设置 BLENDER_EXE 为 Blender 程序路径，其他系统换为相应路径。只新建独立测试文件，不在正在编辑的窗口执行脚本。输入应为可信项目素材。

```powershell
$py = 'python'
$bl = if ($env:BLENDER_EXE) { $env:BLENDER_EXE } else { 'blender' }
$work = New-Item -ItemType Directory -Path (Join-Path $env:TEMP ("plan-" + [guid]::NewGuid()))
& $py scripts/plan_check.py references/block.example.json "$work/plan.json" --near 10
& $py scripts/run_blender.py --blender $bl massing references/block.example.json "$work/base.blend"
& $py scripts/run_blender.py --blender $bl audit "$work/base.blend" "$work/check.json" --spec references/audit.example.json
```

[白模](massing.md)和[检查样例](audit.example.json)为同一个虚构街坊。两基底并集 604 平方米，最近距离 9 米，传入 10 米筛查值会列出一组近邻。两条测试路线均应无表面相交。演示参数无规范含义。脚本不依赖网络，运行器仅向干净后台 Blender 进程传入这两个内置脚本之一。也可用 `blender -b --factory-startup --disable-autoexec --python-exit-code 1 --python scripts/audit.py -- INPUT.blend REPORT.json`。参数用引号保护空格。

## 总平几何

[plan_check.py](../scripts/plan_check.py) 用系统 Python 3.10+、Shapely 2。命令格式为 `python scripts/plan_check.py PLAN.json NEW.json [--reference BASE.json] [--parcels SITES.json] [--near 距离米]`。先统一米制坐标，脚本只比对 frame 字符串，无法发现同名异坐标。示例见 [block.example.json](block.example.json)。

- PLAN 和 BASE 均有 units、frame 和 buildings。每个体量至少给唯一字符串 id 和 xy，可用 holes 表示内环数组。平面核对允许 holes，白模生成器不接受。地块文件将 buildings 换为 parcels，元素含 id、xy 和可选 holes，候选体量的 parcel 指向其 id。一个坐标环为若干 [x,y]。多部件先分件并保存栋号对照表。
- 比对同号体量的交并比 iou、形心偏移 shift_m、面积差 delta_m2、离散边界 Hausdorff 距离。另读 only_reference 与 only_candidate，区分真实增删、改号与漏建。近似边界距离不代表最大实测误差。传入的是设计表时结果只针对该表。要检验建成模型，需从求值后世界坐标抽取对应基底，避免拿同一份设计表自证。
- review 记录正面积相交、指定距离内的近邻和超出本地块的面积。未传 --near 时不报只接触的边。取并集后计算地块内投影比例 plan_fraction。架空、上下叠置和贴建仍需核对分层剖面。uniform_floor_proxy_m2 仅为等截面面积乘层数，层数缺失输出 null。建筑密度、计容面积、间距合规均需另核口径。程序成功只表示计算完成，务必阅读 review 和 comparison。

## 工程体检和路线

[audit.py](../scripts/audit.py) 输入 `INPUT.blend NEW.json [--spec SPEC.json] [--baseline OLD_REPORT.json]`。无 spec 时只作基础检查。报告写入后 issues 非空会以错误状态结束。输入错误可能直接中止，核对新报告、退出码与日志。各项按需提供。

- scene、layer 指定场景及视图层，默认取当前值。rules 对该层的 Blender 对象按名称正则 regex 或自定义属性 property 过滤，可同时给 value 精确匹配。min 或 max 限制数量。例 `{"property":"屋脊方向","value":"南北","min":1}`。对象数不等于建筑栋数。检查相机用 require_camera，独立文件可开 packed_only，要求材质槽用 require_materials。打包及材质检查面向整个文件，含未启用场景。外部路径清单要逐条核实，存在链接不等于文件丢失，材质槽存在也不等于材质表现正确。
- stats 是原始数据块统计，shared_meshes 按多用户网格计数，same_base_geometry 仅按顶点和面索引查重，材质、变形、UV 可不同，严禁据此自动合并。baseline 仅计算数值差，不判好坏。实际显存、内存峰值、取帧耗时和求值后的面数按需另测。
- routes 每条包括唯一 id、同一米制局部系中的有序 xy 折线、检查全宽 width、绝对标高区间 z。例 `{"id":"桥下","xy":[[2,3],[9,8]],"width":3,"z":[1.2,3.4]}`。标高填地面标高加检查偏移值。转角补覆盖段，坡道分小段逐段给标高，验证地面坡度、台阶和上下衔接。只在有明确依据时传 ignore_regex 排除行人等临时物，回看 ignored。
- 对指定帧下依赖图返回的网格实例应用世界变换，按段建立定向长方体，筛查与三角面相交，包括贴边。hits 列路径、从 1 开始的段号、对象和实例原点，原点未必是接触点。outside_xy_bounds 只筛明显越出整体包围范围的路线。**未命中只代表当前检查盒内没发现相交表面**。不能识别全段完全包在实体内部、断路悬空、未覆盖转角、隐藏或未求值物体、未转网格曲线。须另查起终点和地面支承、门洞、桥墩、树池与活动外摆，用反向行走和剖面复看。不能凭此给出最小净宽或法定通行结论。

## 交付复核

1. 同一坐标下抽查总览与独立分区中的地标、地坪、街道接缝。对不应变化的主体核对稳定 ID、世界矩阵、顶点与面索引、UV、材质和场景归属。裁切的背景不套用全量相等规则。必要时分别重跑检查。
2. 预览使用交付版本实际渲染，原图和模型同方向成对排列，标注图号、模式和推定项。测试所有相对链接。独立文件从另一位置试开，链接工程按清单迁移测试。禁止把效果图当作模型预览。
3. 正式覆盖前核对旧版哈希与外部改动，受影响的总览、分区、预览、索引成组替换。若原件已被他人更新，保留两版，先合并。仅在本轮授权范围内替换，出错回退。最后重开最终路径。普通维护不自动清除旧工程。
4. 汇报本轮改动、证据、检查范围、已知差异与尚待测量项。只完成白模或检查时明示当前阶段。
