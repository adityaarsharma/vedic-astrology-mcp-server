# SPDX-License-Identifier: AGPL-3.0-only
"""Copies the Swiss Ephemeris files into the installed PyJHora package. Run once after pip install."""
import os
import shutil

from jhora import const

here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ephe")
for name in sorted(os.listdir(here)):
    shutil.copy(os.path.join(here, name), const._ephe_path)
    print("installed", name)
