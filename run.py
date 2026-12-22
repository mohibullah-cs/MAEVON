"""Start MAEVON:  python run.py   (or double-click run.bat on Windows)."""
import logging
import webbrowser
from threading import Timer

from app import create_app

app = create_app()

if __name__ == "__main__":
    host, port = app.config["HOST"], app.config["PORT"]
    url = f"http://{host}:{port}"
    logging.getLogger("maevon").info("MAEVON is running at %s  (press Ctrl+C to stop)", url)
    Timer(1.2, lambda: webbrowser.open(url)).start()
    app.run(host=host, port=port, debug=False, threaded=True)
