"""PyInstaller 입구. upmu/__main__.py와 같은 일을 한다."""
import sys

from upmu.launch import launch

sys.exit(launch(sys.argv[1:]))
