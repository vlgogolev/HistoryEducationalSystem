"""Регистрация маршрутов по функциональным областям."""


def register_views(app) -> None:
    from views import (
        admin_panel,
        applications,
        auth,
        results,
        statistics,
        testing,
        training,
    )

    auth.register_routes(app)
    training.register_routes(app)
    testing.register_routes(app)
    results.register_routes(app)
    statistics.register_routes(app)
    applications.register_routes(app)
    admin_panel.register_routes(app)
