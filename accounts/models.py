"""Custom user model for the B2B system.

One table with a ``role`` discriminator replaces the class diagram's
User -> {Customer, HR/Finance, Manager} subclassing (01 §4.1).

Wave W1 note: the ``customer`` FK to ``support.Customer`` is intentionally
omitted here. ``support.Customer`` does not exist yet, so a string reference
would break app loading. WP-1.4 (W4) adds it additively as a nullable FK.
"""

from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models


class UserManager(BaseUserManager):
    """Manager for a user model whose login identifier is the email address."""

    use_in_migrations = True

    def _create_user(self, email, name, password, **extra_fields):
        if not email:
            raise ValueError("Users must have an email address.")
        email = self.normalize_email(email)
        user = self.model(email=email, name=name, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, name="", password=None, **extra_fields):
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        return self._create_user(email, name, password, **extra_fields)

    def create_superuser(self, email, name="", password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("role", self.model.Role.MANAGER)

        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")
        return self._create_user(email, name, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    """Staff or customer login. Email is the username field."""

    class Role(models.TextChoices):
        MANAGER = "MANAGER", "Owner / Manager"
        HR_FINANCE = "HR_FINANCE", "HR / Finance"
        SUPPORT = "SUPPORT", "Customer Support"
        MARKETING = "MARKETING", "Marketing"
        CUSTOMER = "CUSTOMER", "Customer"

    email = models.EmailField("email address", unique=True)
    name = models.CharField(max_length=100)
    phone = models.CharField(max_length=20, blank=True)
    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.SUPPORT,
        help_text="Page-level access is enforced from this field (01 §5).",
    )
    customer = models.ForeignKey("support.Customer", null=True, blank=True, on_delete=models.SET_NULL, related_name="users", help_text="Set only when role=CUSTOMER.")
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(
        default=False,
        help_text="Grants access to the Django admin site.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = ["name"]

    class Meta:
        verbose_name = "user"
        verbose_name_plural = "users"
        ordering = ["name", "email"]

    def __str__(self):
        return self.email

    def get_full_name(self):
        return self.name

    def get_short_name(self):
        return self.name.split()[0] if self.name else self.email


# Convenience alias so app code can do ``from accounts.models import Role``.
Role = User.Role