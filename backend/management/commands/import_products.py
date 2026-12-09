"""Команда импорта товаров из YAML-прайса."""
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from backend.models import Shop, User
from backend.services.import_export import (
    PriceImportError,
    import_shop_price,
    parse_yaml,
)


class Command(BaseCommand):
    help = 'Импортирует товары из YAML-файла (по умолчанию data/shop1.yaml)'

    def add_arguments(self, parser):
        parser.add_argument(
            'path',
            nargs='?',
            default='data/shop1.yaml',
            help='Путь к YAML-файлу с прайсом',
        )
        parser.add_argument(
            '--shop-user-email',
            help='Email пользователя-поставщика, к которому привязать магазин',
        )

    def handle(self, *args, **options):
        path = Path(options['path'])
        if not path.exists():
            raise CommandError(f'Файл не найден: {path}')

        user = None
        email = options.get('shop_user_email')
        if email:
            user = User.objects.filter(email=email, type='shop').first()
            if user is None:
                raise CommandError(
                    f'Поставщик с email {email} не найден (type должен быть shop).'
                )

        data = parse_yaml(path.read_bytes())
        shop = Shop.objects.filter(user=user).first() if user else None
        try:
            stats = import_shop_price(data, user=user, shop=shop)
        except PriceImportError as error:
            raise CommandError(str(error)) from error

        self.stdout.write(
            self.style.SUCCESS(
                f"Прайс «{stats['shop']}» импортирован: "
                f"создано {stats['created']}, обновлено {stats['updated']}, "
                f"удалено {stats['deleted']}."
            )
        )
