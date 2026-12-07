"""让 unittest 也能找到 tests/support.py。

pytest.ini 把 tests 加进 pythonpath，所以测试里写 from support import。
预推门禁用 python -m unittest，只把 testlibs 放进 PYTHONPATH，不会读 pytest.ini。
测试包被导入时把本目录补到路径末尾，support 才能被找到，又不会盖住服务自己的 core、db。
"""

import sys
from pathlib import Path

_TESTS_DIR = str(Path(__file__).resolve().parent)
if _TESTS_DIR not in sys.path:
    sys.path.append(_TESTS_DIR)
