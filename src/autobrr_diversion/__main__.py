import threading

from autobrr_diversion.runner import run_worker
from autobrr_diversion.settings import Settings
from autobrr_diversion.web import create_app


app = create_app()


if __name__ == "__main__":
    threading.Thread(target=run_worker, args=(Settings.from_environment(),), daemon=True).start()
    app.run(host="0.0.0.0", port=5000)
