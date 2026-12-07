import os
import sys

from district_doctor.database import Database
from district_doctor.errors import AppError
from district_doctor.gui import MainWindow
from district_doctor.seed import seed
from district_doctor.services import AppContext


def main(argv):
    args = [a for a in argv if not a.startswith("--")]
    db_path = args[0] if args else os.path.join(os.path.dirname(os.path.abspath(__file__)), "district_doctor.db")
    try:
        db = Database(db_path)
    except AppError as exc:
        print(f"Помилка: {exc}", file=sys.stderr)
        return 1
    ctx = AppContext(db)
    if "--demo" in argv:
        seed(ctx)
    MainWindow(ctx).mainloop()
    db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
