"""図の型（1 ファイル 1 つ）。このディレクトリに <名前>.py を置けば `labkit fig` から使える."""

import importlib
import pkgutil

for _m in pkgutil.iter_modules(__path__):
    importlib.import_module(f"{__name__}.{_m.name}")
