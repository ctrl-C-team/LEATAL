import importlib
import pkgutil
from flask import Blueprint, current_app, request, session

moderation_bp = Blueprint(
    "moderation",
    __name__,
    url_prefix="/moderation",
    template_folder="templates",
    static_folder="static",
)


def get_current_admin_id() -> int | None:
    '''
    Lay ma quan tri vien dang dang nhap tu Flask session.
    Ho tro header X-Admin-Id khi chay debug local de test doc lap truoc khi gop phan dang nhap quan tri.
    '''
    admin_id = session.get("ma_quan_tri_vien") or session.get("admin_id")
    if admin_id is None and current_app.debug:
        admin_id = request.headers.get("X-Admin-Id")
    try:
        return int(admin_id) if admin_id is not None else None
    except (TypeError, ValueError):
        return None


def _auto_load_routes() -> None:
    '''Tu dong nap tat ca file trong thu muc routes/ khi khoi tao phan he.'''
    from . import routes

    for _, module_name, is_pkg in pkgutil.iter_modules(routes.__path__):
        if not is_pkg and not module_name.startswith("_"):
            importlib.import_module(f"{__name__}.routes.{module_name}")


_auto_load_routes()
