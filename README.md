# 规划与建筑三维建模 · Urban Planning Modeling

**一个面向城市规划、建筑设计和历史街区复建的 Codex Skill。** 用总平图确定建筑和公共空间的位置，用照片和效果图校核形制，再用 Blender 生成可编辑模型，检查改动对周边街巷的影响。

[安装](#安装) · [运行示例](#运行示例) · [输入格式](references/massing.md) · [检查报告](references/audit.md) · [案例与方法](references/cases.md)

## 楼间距有 4 米，原来的 3 米步行带还能走吗？

下图是仓库自带的虚构街坊。把 B 楼向西移动 5 米，楼间距从 9 米缩至 4 米。原步行带靠近 B 楼，已有 1.5 米宽的部分与楼体重叠。把步行带中心线向西移 2 米，两侧各剩 0.5 米。

![三版总平对照，依次是原始街坊、移楼后原步行带与墙体相交、调整步行带后避开墙体](docs/walkway.svg)

这就是为什么方案比选要同时看**建筑间距、实际走线和竖向净空**。图中只展示一条路线。白模没有真实路面、台阶或门槛，几何检查结果仅供设计推敲。

## 两种用法

| 你的任务 | 从哪里开始 |
|---|---|
| 让 Codex 对照 GIS、CAD、影像、总平、效果图或现场照片建模 | 使用 [SKILL.md](SKILL.md) 组织资料、建模、渲染、复核和分区交付 |
| 已有轮廓数据或 Blender 工程，想直接跑检查 | 用下方命令生成白模、比较基底或只读检查已有工程。脚本可独立使用 |

技能会引导 Codex 根据项目编写必要的处理代码。随附脚本直接接受整理好的米制 JSON 和 `.blend` 文件。DWG、GIS 数据和图片需先提取、配准并校验，复杂古建、曲面屋顶及地形仍需专门建模。

## 安装

将仓库克隆到用户技能目录。已安装同名技能时，先核对它的来源，避免覆盖本地修改。

```sh
git clone https://github.com/thebsf/urban-planning-modeling.git "$HOME/.agents/skills/urban-planning-modeling"
```

在 Codex 中打开项目目录，在新会话中输入以下请求，按需替换资料名称。

> 使用 $urban-planning-modeling，对照现状影像、总平和效果图建立街区 Blender 模型。分开现状与更新方案，先核对楼栋、院落和通道，再深化地标、屋面和材质。请用正北俯视、参考图同机位和街道人视复核，列出推定部分。

已有工程也可以只做检查。

> 使用 $urban-planning-modeling，只读检查这个街区的总览和分区。找出漏栋、坡屋顶方向不一致和新设花池占道的位置。列出对应的对象、资料依据和复核视角，不保存原工程。

## 运行示例

以下命令从**仓库根目录**运行。需要 Python 3.10+。生成和重开模型还需要 Blender，示例在 Windows、Python 3.14.4、Blender 5.3.1 和 Shapely 2.1.2 上测试过。

- 仅二维几何检查需要 Shapely 2.x。若环境中没有，可在选定的虚拟环境执行 `python -m pip install "shapely>=2,<3"`。
- 确保命令行能找到 `blender`，或将环境变量 `BLENDER_EXE` 设为 Blender 可执行文件的完整路径。也可以写成 `python scripts/run_blender.py --blender "路径" massing ...`。
- Blender 在独立后台进程中提供 `bpy` 和 NumPy。输出目录需存在，脚本拒绝覆盖同名模型和报告。重复运行时换一个新目录。

### 1. 计算基底与楼间距

```sh
mkdir out
python scripts/plan_check.py references/block.example.json out/plan.json --near 10
```

打开 `out/plan.json`。两栋建筑的基底并集应为 **604 ㎡**。最近距离为 **9 m**，因此 `review` 中会有一组低于本次 10 m 筛查值的近邻。这个参数只用于演示。

### 2. 生成可编辑白模

```sh
python scripts/run_blender.py massing references/block.example.json out/base.blend
```

用 Blender 打开 `out/base.blend`，能看到一栋 L 形平顶建筑和一栋南北向屋脊的双坡顶建筑。每个体量有独立编号、来源和估算标记，墙面与屋面分材质槽。输入要求见[白模说明](references/massing.md)。

### 3. 重开工程并检查路线

```sh
python scripts/run_blender.py audit out/base.blend out/check.json --spec references/audit.example.json
```

原方案的 `issues` 和 `clearance.hits` 应为空。检查自己的工程时，可先省略 `--spec` 做基础体检，再按实际场景名、坐标、路线宽度和绝对标高编写检查条件。检查只读取工程，报告另存。

### 4. 复现上图中的冲突

复制 [block.example.json](references/block.example.json) 为 `out/option.json`，仅把 B-01 的 `xy` 改成 `[[30,2],[42,2],[42,25],[30,25]]`，保持编号和坐标基准不变。

```sh
python scripts/plan_check.py out/option.json out/compare.json --reference references/block.example.json --near 10
python scripts/run_blender.py massing out/option.json out/option.blend
python scripts/run_blender.py audit out/option.blend out/conflict.json --spec references/audit.example.json
```

最后一条命令**预期以非零状态结束**。查看 `out/conflict.json` 的 `clearance.hits`，应定位到“中间小巷”第 1 段和建筑 B-01。再复制[路线示例](references/audit.example.json) 为 `out/shift.json`，只把“中间小巷”的 `xy` 改为 `[[28,2],[28,22]]`，复查调整后的路线。

```sh
python scripts/run_blender.py audit out/option.blend out/shifted.json --spec out/shift.json
```

## 如何解读结果

| 工具 | 重点看什么 | 适用边界 |
|---|---|---|
| [plan_check.py](scripts/plan_check.py) | 基底、间距、重叠、地块越界、同号轮廓差异 | 以输入平面为准。计算成功仍需查看 `review` 和 `comparison` |
| [massing.py](scripts/massing.py) | 分地块组织的体量、檐高、脊向、来源属性 | 支持单外环平顶和矩形双坡顶。含内洞的整栋院落需另行处理 |
| [audit.py](scripts/audit.py) | 材质槽、外部引用、对象属性、资源规模和网格占道 | 按当前帧、视图层和指定检查范围筛查表面相交。未命中不能证明路面连续或满足通行规范 |

**发布前留意隐私。** 工程和检查报告可能包含本机绝对路径、素材名、坐标和业务属性。请把真实项目数据与代码分开保管，分享前检查内容。测绘精度、法定指标和审查结论需依据项目实测与适用标准单独核验。

## 进一步阅读

- [资料配准与设计推敲](references/planning.md) · 整理证据、核对坐标和时相、比较规划方案。
- [建筑、街道与渲染](references/architecture.md) · 确认地标识别特征、坡屋顶、院落、街道界面与多视角表现。
- [工具、复查与交付](references/audit.md) · 配置检查条件，阅读报告，验证总览与分区。
- [公开案例与街区建模经验](references/cases.md) · 圆明园复原工作流及其他八个建筑与三维场景案例。
