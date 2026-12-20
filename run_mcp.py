"""Launch from any Codex working directory with python -I /path/to/run_mcp.py."""
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from ghostapi.mcp_server import main

    main()
