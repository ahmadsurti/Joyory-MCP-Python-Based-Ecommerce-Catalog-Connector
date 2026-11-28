"""Run the MCP server from a fresh checkout: `python server.py`.

After `pip install -e .` you can also run `joyory-mcp` or `python -m joyory_mcp.server`.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

from joyory_mcp.server import main  # noqa: E402

if __name__ == "__main__":
    main()
