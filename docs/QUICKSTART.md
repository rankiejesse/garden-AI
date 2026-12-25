# 本地启动

要求：Python 3.12 或更新版本。

```bash
python -m venv .venv
# Windows PowerShell
.venv\\Scripts\\Activate.ps1
# macOS / Linux
source .venv/bin/activate

pip install -e .
flower-garden
```

首次启动会在 `./data/garden.sqlite3` 初始化 SQLite 数据库和起步资金/物资。服务通过 MCP stdio 运行，使用支持本地 MCP Server 的客户端配置启动命令 `flower-garden`。

设置数据目录：

```powershell
$env:FLOWER_GARDEN_DATA = "D:\\flower-garden-data"
$env:FLOWER_GARDEN_DB = "D:\\flower-garden-data\\garden.sqlite3"
```

运行测试：

```bash
pip install -e ".[dev]"
pytest
```

SQLite 数据库属于运行数据，不要提交到公开 Git 仓库。
