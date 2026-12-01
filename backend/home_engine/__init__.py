"""Home Management Engine: household profile, rooms, assets, inspection, care plan, readiness. See service.py and routes.py."""
from .routes import home_loop_pass, include_home  # noqa: F401
from .service import on_membership_activated  # noqa: F401
