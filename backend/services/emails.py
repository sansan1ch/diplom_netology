"""Отправка email-уведомлений сервиса."""
import logging

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string

logger = logging.getLogger(__name__)

STATE_TITLES = {
    'basket': 'Корзина',
    'new': 'Новый',
    'confirmed': 'Подтверждён',
    'assembled': 'Собран',
    'sent': 'Отправлен',
    'delivered': 'Доставлен',
    'canceled': 'Отменён',
}


def _send(subject: str, template: str, context: dict, recipients: list[str]) -> None:
    """Рендерит текстовый шаблон и отправляет письмо.

    Ошибки отправки логируются и не прерывают бизнес-операцию:
    недоступность SMTP не должна ломать оформление заказа.
    """
    recipients = [email for email in recipients if email]
    if not recipients:
        logger.warning('Письмо «%s» не отправлено: не указан получатель.', subject)
        return

    body = render_to_string(template, context)
    message = EmailMultiAlternatives(
        subject=subject,
        body=body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=recipients,
    )
    try:
        message.send()
    except Exception:  # noqa: BLE001 — письмо не должно ронять запрос
        logger.exception('Не удалось отправить письмо «%s» на %s', subject, recipients)


def order_items(order):
    """Возвращает позиции заказа с подгруженными связями."""
    return (
        order.ordered_items
        .select_related(
            'product_info__product',
            'product_info__shop',
        )
        .order_by('id')
    )


def send_registration_confirmation(user, token: str) -> None:
    """Письмо с токеном подтверждения регистрации."""
    _send(
        subject='Подтверждение регистрации',
        template='email/registration.txt',
        context={'user': user, 'token': token},
        recipients=[user.email],
    )


def send_password_reset(user, token: str) -> None:
    """Письмо с токеном сброса пароля."""
    _send(
        subject='Сброс пароля',
        template='email/password_reset.txt',
        context={'user': user, 'token': token},
        recipients=[user.email],
    )


def send_order_confirmation(order) -> None:
    """Письмо клиенту с подтверждением приёма заказа."""
    _send(
        subject=f'Заказ №{order.pk} принят',
        template='email/order_confirmation.txt',
        context={
            'order': order,
            'items': order_items(order),
            'state_title': STATE_TITLES.get(order.state, order.state),
        },
        recipients=[order.user.email],
    )


def send_invoice_to_admin(order) -> None:
    """Накладная для администратора: что и у каких поставщиков заказать."""
    grouped_items: dict[str, list] = {}
    for item in order_items(order):
        grouped_items.setdefault(item.product_info.shop.name, []).append(item)

    _send(
        subject=f'Накладная по заказу №{order.pk}',
        template='email/invoice.txt',
        context={
            'order': order,
            'grouped_items': grouped_items,
            'items': order_items(order),
        },
        recipients=[settings.ADMIN_EMAIL],
    )


def send_order_status_changed(order, old_state: str, new_state: str) -> None:
    """Уведомление клиента об изменении статуса заказа."""
    _send(
        subject=f'Статус заказа №{order.pk} изменён',
        template='email/order_status.txt',
        context={
            'order': order,
            'items': order_items(order),
            'old_state': STATE_TITLES.get(old_state, old_state),
            'new_state': STATE_TITLES.get(new_state, new_state),
        },
        recipients=[order.user.email],
    )
