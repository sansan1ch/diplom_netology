"""Сигналы: отправка писем при регистрации и сбросе пароля."""
from django.db.models.signals import post_save
from django.dispatch import receiver
from django_rest_passwordreset.signals import reset_password_token_created

from backend.models import ConfirmEmailToken, User
from backend.services import emails


@receiver(post_save, sender=User)
def notify_new_user(sender, instance: User, created: bool, **kwargs):
    """Отправляем письмо с токеном подтверждения почты новому пользователю."""
    if created and not instance.is_active:
        token, _ = ConfirmEmailToken.objects.get_or_create(user=instance)
        emails.send_registration_confirmation(instance, token.key)


@receiver(reset_password_token_created)
def notify_password_reset(sender, instance, reset_password_token, **kwargs):
    """Отправляем письмо с токеном восстановления пароля."""
    emails.send_password_reset(
        reset_password_token.user,
        reset_password_token.key,
    )
