"""`python -m api`: starts the API on this computer only, unless told otherwise.

The default address is 127.0.0.1: nobody on the network can reach it. The server does not
announce what it is (`server_header=False`). Behind the interface, in production, the host and the
port come from the command line of the host.
"""

import argparse

import uvicorn


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m api", description=__doc__.split("\n")[0])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    arguments = parser.parse_args(argv)
    uvicorn.run(
        "api.app:create_app",
        factory=True,
        host=arguments.host,
        port=arguments.port,
        server_header=False,
    )


if __name__ == "__main__":
    main()
