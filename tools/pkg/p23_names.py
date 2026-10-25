"""Moved 2026-10-20 (P2.4 step-1 helper): the P2.3 step-2 name writer is an engine-base patch and lives in
tools/pkg/engine/patches/p23_names.py now. This old path keeps working (same arguments, same exit codes):
  python3 -I tools/pkg/p23_names.py DISC [--dry] [--rollback] | --sim
"""
import os
import runpy
import sys

NEW = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'engine', 'patches', 'p23_names.py')

if __name__ == '__main__':
    sys.argv[0] = NEW
    sys.dont_write_bytecode = True
    runpy.run_path(NEW, run_name='__main__')
