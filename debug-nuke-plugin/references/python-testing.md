# 纯逻辑测试：用 Nuke 自带 Python

Nuke 自带 Python 是能 `import nuke` 的解释器；Python 2.7 的 `.venv` 加载不了 `nuke.pyd`，从 Nuke Python 派生 venv 又会在加载 `_nuke` 时 access violation。pytest 用 `pip --target` 装到工作区再注入 `PYTHONPATH`。

下面的命令先按 SKILL.md 第 1 节赋值 `$NukePath` 与 `$NukePython`：

```powershell
$RepoRoot = (Get-Location).Path
$SiteDir = Join-Path $RepoRoot '.scratch\nuke-py\site'

# 一次性准备
& $NukePython -m pip install --target $SiteDir pytest==8.3.5

# 每次运行
$env:PATH = "${NukePath};" + $env:PATH
$env:PYTHONPATH = "${SiteDir};${RepoRoot}\lib\site-packages;${RepoRoot}\lib;${RepoRoot}"
& $NukePython -m pytest -q
```

`Nuke 10.5` 自带的 Python 2.7 没有 pip，pytest 8 也不支持 2.7，因此上面的 pytest 流程不适用于 10.5；这类版本改用仓库自己的测试方式或升级 Nuke 版本验证。

类型检查：`pnpx pyright`，新增文件必须 0 errors，仓库既有基线错误不算。
