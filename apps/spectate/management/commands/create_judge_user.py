"""Management command to create or update a Django staff judge user."""

from typing import Any

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Create or update a Django staff user for accessing the /judge/ hub."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("--username", default="judge", help="Staff username (default: judge).")
        parser.add_argument(
            "--password",
            required=True,
            help="Password for the judge staff account.",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        username: str = options["username"].strip()
        password: str = options["password"]
        if not username or not password:
            raise CommandError("Both --username and --password are required.")

        User = get_user_model()
        user, created = User.objects.get_or_create(username=username)
        user.is_staff = True
        user.set_password(password)
        user.save()

        action = "Created" if created else "Updated"
        self.stdout.write(f"{action} staff judge user '{username}'.")
