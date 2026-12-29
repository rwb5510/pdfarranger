# Copyright (C) 2026 pdfarranger contributors
#
# pdfarranger is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License along
# with this program; if not, write to the Free Software Foundation, Inc.,
# 51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA.

"""Page operations live where upstream keeps them, so its fixes merge."""

import builtins
import dis
import subprocess
import sys
import types
import unittest

from pdfarranger.document import Document
from pdfarranger import pdfarranger as app_module


def global_names(code):
    for ins in dis.get_instructions(code):
        if ins.opname in ("LOAD_GLOBAL", "LOAD_NAME"):
            yield ins.argval
    for const in code.co_consts:
        if isinstance(const, types.CodeType):
            yield from global_names(const)


class LayoutTests(unittest.TestCase):
    def test_document_inherits_page_operations(self):
        self.assertTrue(issubclass(Document, app_module.PageOperations))
        for name in ("rotate_page", "iv_dnd_received_data", "crop", "duplicate"):
            self.assertIn(name, vars(app_module.PageOperations))
            self.assertNotIn(name, vars(Document))

    @unittest.skipIf(app_module.Gtk is None, "needs real imports")
    def test_every_global_used_by_page_operations_exists(self):
        missing = set()
        for member in vars(app_module.PageOperations).values():
            func = getattr(member, "__func__", member)
            func = getattr(func, "__wrapped__", func)
            if isinstance(func, types.FunctionType):
                missing |= {n for n in global_names(func.__code__)
                            if not hasattr(app_module, n) and not hasattr(builtins, n)}
        self.assertEqual(missing, set())

    def test_modules_import_in_any_order(self):
        for first in ("document", "window", "pdfarranger"):
            subprocess.run([sys.executable, "-c", f"import pdfarranger.{first}"], check=True)


if __name__ == "__main__":
    unittest.main()
