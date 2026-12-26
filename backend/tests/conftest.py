"""pytest 公共配置：保证 backend 目录在 sys.path 中。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
