"""`python -m api`: starts the API on this computer only, unless told otherwise.

The default address is 127.0.0.1: nobody on the network can reach it. The server does not
announce what it is (`server_header=False`). Behind the interface, in production, the host and the
port come from the command line of the host.
"""

import argparse
import os

import uvicorn

from api import memory
from core.cpu import limit_math_threads


def preload_models() -> None:
    """Reads the tokenizer of the skill extractor now. Reading it briefly takes about 390 MB, for the
    66 MB it keeps: that fits in a container of 512 MB only while little else is loaded, and the
    server loads the whole application when it starts."""
    if os.environ.get("GETHIRED_MODELS") != "torch":
        from core import runtime

        runtime.preload()


def main(argv: list[str] | None = None, *, min_free_gb: float | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m api", description=__doc__.split("\n")[0])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--min-free-gb", type=float, default=memory.default_minimum() if min_free_gb is None else min_free_gb,
                        help="refuse to load the models with less free memory than this (0: never refuse)")
    arguments = parser.parse_args(argv)
    limit_math_threads()  # before numpy is loaded by anything below
    memory.require_free(arguments.min_free_gb)  # before the models are loaded, not after
    preload_models()
    uvicorn.run(
        "api.app:create_app",
        factory=True,
        host=arguments.host,
        port=arguments.port,
        server_header=False,
    )


if __name__ == "__main__":
    main()
