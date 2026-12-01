"""演示项目的测试由项目自己运行：在 app 目录执行 python3 -m unittest。同级的 lib 仓库加入导入路径。"""
from pathlib import Path
import sys

LIB = Path(__file__).resolve().parents[2] / 'lib'
if str(LIB) not in sys.path:
    sys.path.insert(0, str(LIB))
