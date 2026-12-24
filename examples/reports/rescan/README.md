# causal-conv1d 补丁前后静态重扫

两份 JSON 来自对 [Dao-AILab/causal-conv1d 的同一提交](https://github.com/Dao-AILab/causal-conv1d/tree/cd81f0413cad2fc1e6f17e785ac39f59aae690cd)
的两次独立扫描。第一次扫描干净的 Git 检出，随后在同一目录应用
[示例补丁](../../patches/causal-conv1d-maca.patch)，仅修改 `setup.py`，第二次扫描未提交的工作区。
两份报告的提交号相同，扫描 ID 和已索引文件摘要不同。

| 观测项 | [修改前](causal-conv1d-before.json) | [修改后](causal-conv1d-after.json) |
| --- | --- | --- |
| 来源 | git-commit | working-tree |
| 分析文件数 | 26 | 26 |
| 阻塞 / 警告 / 提示 | 0 / 6 / 4 | 0 / 5 / 4 |
| 迁移任务 | 4 | 3 |
| 硬件验证快照 | not-run | not-run |

## 在终端复核

从 MXReady 仓库根目录启动 `mxready`，在扫描工作区输入以下命令。

```text
/report examples/reports/rescan/causal-conv1d-before.json
/detail 6
/plan
/report examples/reports/rescan/causal-conv1d-after.json
/compare examples/reports/rescan/causal-conv1d-before.json
```

对比结果为新增 0、消失 1、保留 9，保留项的级别和次数均未变化。
消失的是原报告第 6 项 `MXR-ARCH-002`，涉及 `setup.py` 的 18 次命中。
按 Esc 关闭窗口，输入 `/plan` 查看剩余工作。先核对 `.github/scripts/build.sh:10`
的 CUDA 路径，再复核内核资源约束和 warp 同步语义。用 `/compare --reset` 解除基线。

静态命中消失无法证明补丁正确或硬件兼容。生成样例时未执行被扫描项目的构建或测试，
也没有沿用其他报告的硬件结果。上级目录中两份历史报告复用了同一扫描 ID，
内容不同，保留原样用于检查身份冲突。

## 复现扫描

使用 Windows、Python 3.14.2、MXReady 1.1.0、默认规则集 5，无附加规则。
两次 `mxready-scan` 均退出 0。以下命令在 MXReady 根目录执行，需安装 CLI，
并使用新的临时目录及独立 Git 检出。原样例使用本地克隆并将 origin 指向上游。

```bash
work=$(mktemp -d)
commit=cd81f0413cad2fc1e6f17e785ac39f59aae690cd
git clone --no-checkout https://github.com/Dao-AILab/causal-conv1d "$work/source"
git -C "$work/source" -c core.autocrlf=false checkout --detach "$commit"
mxready-scan "$work/source" --commit "$commit" --output "$work/before"
git -C "$work/source" -c core.autocrlf=false apply --check "$PWD/examples/patches/causal-conv1d-maca.patch"
git -C "$work/source" -c core.autocrlf=false apply "$PWD/examples/patches/causal-conv1d-maca.patch"
mxready-scan "$work/source" --commit "$commit" --output "$work/after"
```

重跑会生成新的扫描 ID 和时间戳。复核时先核对规则摘要、分析配置、来源和扫描范围，
再比较规则 ID、相对路径、级别和次数。
