"""`python -m api`: starts the API on this computer only, unless told otherwise.

The default address is 127.0.0.1: nobody on the network can reach it. The server does not
announce what it is (`server_header=False`). Behind the interface, in production, the host and the
port come from the command line of the host.
"""

import argparse

import uvicorn

from api import memory


def main(argv: list[str] | None = None, *, min_free_gb: float = memory.PROCESSOR_MIN_FREE_GB) -> None:
    parser = argparse.ArgumentParser(prog="python -m api", description=__doc__.split("\n")[0])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--min-free-gb", type=float, default=min_free_gb,
                        help="refuse to load the models with less free memory than this (0: never refuse)")
    arguments = parser.parse_args(argv)
    memory.require_free(arguments.min_free_gb)  # before the models are loaded, not after
    uvicorn.run(
        "api.app:create_app",
        factory=True,
        host=arguments.host,
        port=arguments.port,
        server_header=False,
    )


if __name__ == "__main__":
    main()
