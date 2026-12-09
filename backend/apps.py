"""Конфигурация приложения backend."""
from django.apps import AppConfig


class BackendConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'backend'
    verbose_name = 'Сервис заказа товаров'

    def ready(self):
        """Подключаем обработчики сигналов (email-уведомления)."""
        from . import signals  # noqa: F401
