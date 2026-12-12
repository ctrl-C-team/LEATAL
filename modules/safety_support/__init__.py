import importlib
import pkgutil
from flask import Blueprint, current_app, request, session

safety_support_bp = Blueprint(
    "safety_support",
    __name__,
    url_prefix="/safety",
    template_folder="templates",
    static_folder="static",
)


def get_current_user_id() -> int | None:
    '''
    Lay ma nguoi dung dang dang nhap tu Flask session.
    Ho tro header X-User-Id khi chay debug local de test doc lap truoc khi gop phan dang nhap.
    '''
    uid = session.get("ma_nguoi_dung") or session.get("user_id")
    if uid is None and current_app.debug:
        uid = request.headers.get("X-User-Id")
    try:
        return int(uid) if uid is not None else None
    except (TypeError, ValueError):
        return None


def _auto_load_routes() -> None:
    '''Tu dong nap tat ca file trong thu muc routes/ khi khoi tao phan he.'''
    from . import routes

    for _, module_name, is_pkg in pkgutil.iter_modules(routes.__path__):
        if not is_pkg and not module_name.startswith("_"):
            importlib.import_module(f"{__name__}.routes.{module_name}")


_auto_load_routes()
