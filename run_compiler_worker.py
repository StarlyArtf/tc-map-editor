"""Console-enabled entry point; the GUI launches it without a visible console."""
from tclevel.compiler_worker import main

if __name__=='__main__':
    raise SystemExit(main())
