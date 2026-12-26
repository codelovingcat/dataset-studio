"""Local launch entry point for Dataset Studio."""

import argparse
import os
import threading
import webbrowser
from pathlib import Path

import uvicorn
from dotenv import load_dotenv

from studio.api import create_app


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--port", type=int, default=8765)
    cli.add_argument("--no-browser", action="store_true")
    args = cli.parse_args()
    load_dotenv(Path(__file__).with_name(".env"))
    app = create_app()
    url = os.getenv("STUDIO_ORIGIN") or f"http://127.0.0.1:{args.port}"
    print("Dataset Studio  " + url)
    if not args.no_browser and not os.getenv("STUDIO_ORIGIN"):
        timer = threading.Timer(1.0, webbrowser.open, args=(url,))
        timer.daemon = True
        timer.start()
    uvicorn.run(app, host="127.0.0.1", port=args.port, access_log=False)


if __name__ == "__main__":
    main()
